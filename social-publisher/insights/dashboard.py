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
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"daily-rates"))
from model import FIELDS, PAGE_ID, SAST, safe_url, AnalyticsError
from posting_slots import slot_for_date
from telegram_collector import load_telegram_receipts
from instagram_buffer import verified_receipts as instagram_buffer_receipts
from linkedin_buffer import verified_receipts as linkedin_buffer_receipts
from x_buffer import verified_receipts as x_buffer_receipts
from post_catalog import POST_NAMES, campaign_key, post_name, receipt_sources, load_receipts, ReceiptError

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

def _metric(value):
    if value is None:
        return "N/A"
    if isinstance(value,bool) or not isinstance(value,int) or value<0:
        raise AnalyticsError("invalid dashboard metric")
    return f"{value:,}"

def _has_metric_values(post):
    values=list(post.get("metrics",{}).values())+[post.get("impressions"),post.get("reposts"),post.get("clicks")]
    return any(value is not None for value in values)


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
            if key not in result or dt>datetime.fromisoformat(result[key]["collected_at_sast"]):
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
            'platform': 'facebook', 'provider_post_id': pid,
            'campaign_key': r['campaign_key'], 'post_name': post_name(r),
            'mode': r.get('mode'), 'date_sast': r['date_sast'],
            'published_at_sast': r['published_at_sast'], 'public_url': link,
            'metrics': {name: post['metrics'].get(name) if post else None for name in FIELDS},
            'collected_at_sast': post['collected_at_sast'] if post else None,
            'status': 'Measured' if post else 'Metrics pending',
        })
    docs = Path(facebook_receipts).parent.parent
    if Path(facebook_receipts).parent.name == 'daily-rates' and docs.name == 'docs':
        for r in load_telegram_receipts(docs):
            post = latest.get(('telegram', r['provider_post_id']))
            if post is not None and any(post.get(name) != r[name] for name in ('date_sast', 'public_url', 'published_at_sast')):
                raise AnalyticsError('Telegram metrics mismatch verified receipt')
            results.append({
                'platform': 'telegram', 'provider_post_id': r['provider_post_id'],
                'campaign_key': r['campaign_key'], 'post_name': post_name(r),
                'mode': r.get('mode'), 'date_sast': r['date_sast'],
                'published_at_sast': r['published_at_sast'], 'public_url': r['public_url'],
                'metrics': {name: post['metrics'].get(name) if post else None for name in FIELDS},
                'collected_at_sast': post['collected_at_sast'] if post else None,
                'status': 'Measured' if post else 'Metrics pending',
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
                'status': 'Measured' if post else 'Metrics pending',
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
                'status': 'Measured' if post else 'Metrics pending',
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
        if item.get("platform") != platform:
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

def render(*, posts: list[dict], now: datetime) -> str:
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
            vals=[p.get(field) if field in ("impressions","reposts","clicks") else p["metrics"].get(field) for p in group]
            known=[v for v in vals if v is not None]
            return (f"{sum(known):,}" if known else "N/A",len(known),len(vals))
        if platform=="x":
            tiles=[("Impressions","impressions"),("Likes","likes"),("Reposts","reposts")]
        else:
            tiles=[(audience_label(platform),"unique_viewers" if platform=="facebook" else "reach"),
                   ("Impressions" if platform=="linkedin" else "Views","impressions" if platform=="linkedin" else "views"),
                   ("Reactions" if platform=="linkedin" else "Interactions","reactions" if platform=="linkedin" else "interactions")]
        freshness=_latest_sync(posts,platform=platform,now=now)
        if platform=="x":
            states={p.get("metric_status") for p in group}
            if "awaiting_initial_sync" in states:
                summary_note="Buffer has not completed its first daily X metrics sync yet. It can take up to 24 hours after publication; this dashboard will check again automatically."
            elif "zero_filled_unavailable" in states:
                summary_note="Buffer returned zero-filled or unreported values. Its API defaults unreported metrics to zero, so ambiguous values remain N/A."
            else:
                summary_note="X likes are normalized by Buffer as reactions. Impressions, likes, reposts and clicks are shown when the provider reports them."
        elif platform=="telegram":
            summary_note="Public views are approximate and include forwarded copies and repeat views. Unique reach and engagement are unavailable."
        else:
            summary_note="Sum of post counts; audience is not deduplicated across posts."
        tile_html=[]
        for label,field in tiles:
            value,covered,denominator=total(field)
            tile_html.append('<div><span>'+_esc(label)+'</span><strong>'+_esc(value)+'</strong><small>'+_esc(covered)+' / '+_esc(denominator)+' available</small></div>')
        platform_name="LinkedIn" if platform=="linkedin" else "X" if platform=="x" else platform.title()
        return ('<article class="platform-card"><div class="platform-head"><div>'
                '<div class="eyebrow">'+_esc(platform.upper())+'</div>'
                '<h3>'+_esc(platform_name)+'</h3></div>'
                '<span class="tiny-pill">'+_esc(len(group))+(" post" if len(group)==1 else " posts")+'</span></div>'
                '<div class="platform-grid">'+''.join(tile_html)+'</div>'
                '<p class="platform-foot">'+_esc(summary_note)+'<br>'+_esc(len(measured))+' measured records · '+_esc(freshness)+'</p>'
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
        f'{measured} of {len(posts)} posts have metric snapshots. '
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
        measured_reach=sum(_has_metric_values(p) for p in group) if platform=="x" else sum(p["metrics"].get("views" if platform == "telegram" else audience_field(p)) is not None for p in group)
        if not group:
            label="NO TRACKED POSTS"
            explanation="No verified posts in this reporting source. This does not prove no posts were published."
        elif not latest:
            label="NO METRICS"
            explanation="Tracked posts exist, but no metric snapshots are available."
        elif age_hours > 36:
            label="STALE SNAPSHOT"
            explanation="Latest stored metrics are older than 36 hours at report generation."
        elif platform == 'x' and any(p.get("metric_status")=="awaiting_initial_sync" for p in group) and measured_reach==0:
            label="AWAITING FIRST SYNC"
            explanation="The X post is verified, but Buffer has not completed its first daily post-metrics ingestion. Initial values may take up to 24 hours after publication."
        elif platform == 'x':
            label="PARTIAL COVERAGE" if measured_reach < len(group) else "CURRENT SNAPSHOT"
            explanation="Buffer's experimental post-metrics API returns only metrics currently reported by X. Missing or zero-filled values remain N/A."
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
        return ('<div class="health-row"><div><strong>'+_esc(("LinkedIn" if platform=="linkedin" else platform.title()))+'</strong>'
                '<p>'+_esc(explanation)+'</p></div><div class="health-side">'
                '<span class="health-label">'+_esc(label)+'</span>'
        measure_name="public views" if platform=="telegram" else "usable metrics" if platform=="x" else audience_label(platform).lower()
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

    series_cards = ''.join(
        _card(name, str(sum(campaign_key(p) == key for p in posts)), 'Verified posts')
        for key, name in POST_NAMES.items()
    )
    table=[]
    for p in posts[:90]:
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
        last_sync=p.get("collected_at_sast")
        sync_label=(datetime.fromisoformat(last_sync).astimezone(SAST).strftime("%Y-%m-%d %H:%M")
                    if last_sync else "N/A")
        if p["platform"]=="x" and p.get("metric_status")=="awaiting_initial_sync":
            sync_label="Awaiting first Buffer sync"
        if last_sync and (now-datetime.fromisoformat(last_sync).astimezone(SAST)).total_seconds()>36*3600:
            sync_label+=" · STALE"
        table.append(
            "<tr><td>"+_esc(platform)+"</td><td class=\"post-name\">"+_esc(post_name(p))+"</td><td>"+_esc(date_label)+"</td>"
            "<td>"+_esc(_slot_label(p))+"</td>"
            "<td>"+_esc(_metric(metric.get(audience_field(p))) + ("*" if audience_discrepancy(p) else ""))+"</td>"
            "<td>"+_esc(_metric(metric["views"]))+"</td>"
            "<td>"+_esc(_metric(p.get("impressions")))+"</td>"
            "<td>"+_esc(_metric(metric["interactions"]))+"</td>"
            "<td>"+_esc(_metric(metric["reactions"] if p["platform"]=="linkedin" else metric["likes"]))+"</td>"
            "<td>"+_esc(_metric(metric["comments"]))+"</td>"
            "<td>"+_esc(_metric(metric["shares"]))+"</td>"
            "<td>"+_esc(_metric(metric["saves"]))+"</td>"
            "<td>"+_esc(_metric(p.get("reposts")))+"</td>"
            "<td>"+_esc(_metric(p.get("clicks")))+"</td>"
            "<td>"+_esc(maturity)+"</td>"
            "<td>"+_esc(sync_label)+"</td>"
            '<td><a href="'+_esc(p["public_url"])+'" target="_blank" rel="noopener noreferrer">View post</a></td></tr>'
        )
    table_html="".join(table) if table else '<tr><td colspan="17">No verified posts yet. Metrics will appear after collection.</td></tr>'
    template="""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CoinoSwap | Social Analytics</title>
<style>
.brand-logo{display:block;width:230px;max-width:100%;height:auto;margin:0 0 24px}.cards.series-cards{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));margin-bottom:20px}.post-name{font-weight:700;color:var(--gold)}
:root{color-scheme:dark;--bg:#0d0e10;--panel:#191a1d;--panel2:#151618;--stroke:#37332b;--gold:#e8bd64;--goldsoft:#bda06c;--ink:#f5f1e8;--muted:#b7afa0;--quiet:#918c85}
                '<div class="platform-grid">'+''.join(tile_html)+'</div>'
                        '<p class="platform-foot">'+_esc(summary_note)+'<br>'+_esc(len(measured))+' measured records · '+_esc(freshness)+'</p>'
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
        f'{measured} of {len(posts)} posts have metric snapshots. '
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
        measured_reach=sum(p["metrics"].get("views" if platform == "telegram" else audience_field(p)) is not None for p in group)
        if not group:
            label="NO TRACKED POSTS"
            explanation="No verified posts in this reporting source. This does not prove no posts were published."
        elif not latest:
            label="NO METRICS"
            explanation="Tracked posts exist, but no metric snapshots are available."
        elif age_hours > 36:
            label="STALE SNAPSHOT"
            explanation="Latest stored metrics are older than 36 hours at report generation."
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
        return ('<div class="health-row"><div><strong>'+_esc(("LinkedIn" if platform=="linkedin" else platform.title()))+'</strong>'
                '<p>'+_esc(explanation)+'</p></div><div class="health-side">'
                '<span class="health-label">'+_esc(label)+'</span>'
                '<small>'+_esc(f"{measured_reach}/{len(group)} tracked posts have {"public views" if platform == "telegram" else audience_label(platform).lower()}")
                +'</small></div></div>')
    health_html=health_row("facebook")+health_row("instagram")+health_row("telegram")+health_row("linkedin")+health_row("x")
    week_count=sum((now-_timestamp(p)).total_seconds() <= 7*86400
                   and (now-_timestamp(p)).total_seconds() >= 0 for p in posts)
    month_count=sum((now-_timestamp(p)).total_seconds() <= 30*86400
                    and (now-_timestamp(p)).total_seconds() >= 0 for p in posts)

    series_cards = ''.join(
        _card(name, str(sum(campaign_key(p) == key for p in posts)), 'Verified posts')
        for key, name in POST_NAMES.items()
    )
    table=[]
    for p in posts[:90]:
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
        last_sync=p.get("collected_at_sast")
        sync_label=(datetime.fromisoformat(last_sync).astimezone(SAST).strftime("%Y-%m-%d %H:%M")
                    if last_sync else "N/A")
        if last_sync and (now-datetime.fromisoformat(last_sync).astimezone(SAST)).total_seconds()>36*3600:
            sync_label+=" · STALE"
        table.append(
            "<tr><td>"+_esc(platform)+"</td><td class=\"post-name\">"+_esc(post_name(p))+"</td><td>"+_esc(date_label)+"</td>"
            "<td>"+_esc(_slot_label(p))+"</td>"
            "<td>"+_esc(_metric(metric.get(audience_field(p))) + ("*" if audience_discrepancy(p) else ""))+"</td>"
            "<td>"+_esc(_metric(metric["views"]))+"</td>"
            "<td>"+_esc(_metric(p.get("impressions")))+"</td>"
            "<td>"+_esc(_metric(metric["interactions"]))+"</td>"
            "<td>"+_esc(_metric(metric["reactions"] if p["platform"]=="linkedin" else metric["likes"]))+"</td>"
            "<td>"+_esc(_metric(metric["comments"]))+"</td>"
            "<td>"+_esc(_metric(metric["shares"]))+"</td>"
            "<td>"+_esc(_metric(metric["saves"]))+"</td>"
            "<td>"+_esc(_metric(p.get("reposts")))+"</td>"
            "<td>"+_esc(_metric(p.get("clicks")))+"</td>"
            "<td>"+_esc(maturity)+"</td>"
            "<td>"+_esc(sync_label)+"</td>"
            '<td><a href="'+_esc(p["public_url"])+'" target="_blank" rel="noopener noreferrer">View post</a></td></tr>'
        )
    table_html="".join(table) if table else '<tr><td colspan="17">No verified posts yet. Metrics will appear after collection.</td></tr>'
    template="""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CoinoSwap | Social Analytics</title>
<style>
.brand-logo{display:block;width:230px;max-width:100%;height:auto;margin:0 0 24px}.cards.series-cards{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));margin-bottom:20px}.post-name{font-weight:700;color:var(--gold)}
:root{color-scheme:dark;--bg:#0d0e10;--panel:#191a1d;--panel2:#151618;--stroke:#37332b;--gold:#e8bd64;--goldsoft:#bda06c;--ink:#f5f1e8;--muted:#b7afa0;--quiet:#918c85}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;min-width:320px;padding:0;background:radial-gradient(ellipse at 15% 0%,#292319 0,transparent 36%),var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI",Arial,sans-serif}main{max-width:1440px;margin:0 auto;padding:34px 34px 60px}a{color:var(--gold);text-underline-offset:3px}a:hover{color:#ffdc96}a:focus-visible{outline:2px solid var(--gold);outline-offset:4px;border-radius:3px}.eyebrow{font-size:11px;letter-spacing:.19em;color:var(--gold);font-weight:800;text-transform:uppercase}h1{font-size:clamp(26px,3.2vw,40px);letter-spacing:-.04em;line-height:1.12;margin:10px 0 14px;font-weight:750}h2{font-size:21px;letter-spacing:-.02em;margin:0 0 8px}h3{margin:5px 0 0;font-size:22px}p{margin:0 0 16px}.muted,.note{color:var(--muted);font-size:13px}.head{display:flex;align-items:flex-start;justify-content:space-between;gap:18px;flex-wrap:wrap;padding:12px 0 26px;border-bottom:1px solid var(--stroke)}.head .muted{margin:0}.pill,.tiny-pill{display:inline-flex;align-items:center;gap:7px;border:1px solid #70572d;border-radius:99px;padding:7px 13px;color:var(--gold);font-size:11px;letter-spacing:.055em;font-weight:700}.tiny-pill{border-color:#454137;padding:4px 9px;color:var(--muted);letter-spacing:0}.topnav{display:flex;gap:10px;flex-wrap:wrap;margin-top:19px}.topnav a{display:inline-block;padding:7px 12px;border:1px solid var(--stroke);background:#161618;border-radius:8px;text-decoration:none;font-size:12px;color:var(--muted)}.topnav a:hover{border-color:var(--gold);color:var(--gold)}.section-head{display:flex;align-items:baseline;justify-content:space-between;gap:14px;flex-wrap:wrap;margin:34px 0 16px}.section-head p{margin:0}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:22px 0 10px}.card{background:linear-gradient(160deg,#222019,var(--panel) 70%);border:1px solid var(--stroke);border-radius:15px;padding:21px;min-height:136px}.card-label{font-size:12px;color:#c4b9a8}.card-value{font-size:clamp(24px,2.8vw,34px);letter-spacing:-.025em;color:var(--gold);font-weight:800;margin:11px 0 5px}.note{font-size:11px}.platform-layout{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.platform-card,.reach-card,.quality-card{background:var(--panel2);border:1px solid var(--stroke);border-radius:15px;padding:22px}.platform-head{display:flex;justify-content:space-between;align-items:start;gap:15px}.platform-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-top:20px}.platform-grid div{border-right:1px solid #302e2b;padding-right:8px;min-width:0}.platform-grid div:last-child{border:0}.platform-grid span,.platform-grid small{display:block;color:var(--muted);font-size:11px}.platform-grid strong{display:block;font-size:25px;color:var(--gold);margin:4px 0;letter-spacing:-.03em}.platform-foot{color:var(--muted);font-size:11px;margin:17px 0 0;padding-top:12px;border-top:1px solid var(--stroke)}.analysis-grid{display:grid;grid-template-columns:1.15fr 1fr;gap:16px}.reach-meta{display:flex;justify-content:space-between;gap:10px;font-size:12px;margin:10px 0 6px}.reach-meta span{color:var(--muted)}.track{height:9px;background:#333029;border-radius:12px;overflow:hidden}.fill{height:100%;background:linear-gradient(90deg,#916929,#f2cd7c);border-radius:12px}.empty{border:1px dashed #4e4435;border-radius:10px;padding:19px;color:var(--muted);font-size:13px;margin:15px 0}.quality-card p{color:var(--muted);font-size:13px;line-height:1.7}.quality-card strong{color:var(--ink)}.report-bar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:25px 0 16px}.download{padding:11px 16px;background:var(--gold);color:#181713;border-radius:9px;font-weight:800;font-size:12px;text-decoration:none}.download:hover{background:#ffdc91;color:#181713}.table-scroll{overflow-x:auto;border:1px solid var(--stroke);border-radius:13px;scrollbar-color:#94713f #1b1b1b}table{width:100%;min-width:960px;border-collapse:collapse;background:#171719}th,td{padding:15px 13px;text-align:left;border-bottom:1px solid #34302b;font-size:12px;white-space:nowrap}th{text-transform:uppercase;letter-spacing:.055em;color:#ffda89;font-size:12px;font-weight:800;background:#2c281f;position:sticky;top:0;white-space:nowrap;text-shadow:0 1px 1px #111}tbody tr:hover{background:#27231c}tbody tr:last-child td{border-bottom:0}.status-note{color:var(--muted);font-size:12px;margin:12px 0 0}.measurement{padding:20px;background:#18191b;border:1px solid var(--stroke);border-radius:13px;color:var(--muted);font-size:13px;line-height:1.7}footer{margin-top:29px;padding-top:17px;border-top:1px solid var(--stroke);color:var(--quiet);font-size:11px}.health-panel{background:var(--panel2);border:1px solid var(--stroke);border-radius:15px;padding:21px}.health-row{display:flex;justify-content:space-between;gap:20px;padding:16px 0;border-top:1px solid var(--stroke)}.health-row:first-child{border-top:0;padding-top:3px}.health-row p{font-size:12px;color:var(--muted);margin:4px 0 0;max-width:650px}.health-side{min-width:155px;text-align:right}.health-label{font-size:11px;color:var(--gold);font-weight:800;letter-spacing:.035em}.health-side small{display:block;color:var(--muted);font-size:11px;margin-top:6px}.tracking-stats{display:flex;flex-wrap:wrap;gap:10px;margin-top:14px}.tracking-stats span{border:1px solid var(--stroke);padding:6px 9px;border-radius:8px;font-size:12px;color:var(--muted)}@media(max-width:650px){.health-row{flex-direction:column;gap:8px}.health-side{text-align:left}}
@media(max-width:1050px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.analysis-grid{grid-template-columns:1fr}}@media(max-width:700px){main{padding:18px 15px 48px}.head{padding-top:9px}.platform-layout{grid-template-columns:1fr}.platform-card,.reach-card,.quality-card{padding:17px}.card{padding:17px;min-height:124px}.platform-grid strong{font-size:21px}.report-bar{align-items:flex-start}.grid{gap:9px}}@media(max-width:370px){.grid{grid-template-columns:1fr}.platform-grid{gap:7px}}
</style></head><body><main>
<div class="head"><div><img class="brand-logo" src="assets/coinoswap-logo.png" alt="CoinoSwap — by Coinoisseurs" width="2048" height="558"><div class="eyebrow">PERFORMANCE INTELLIGENCE</div><h1>Social Publishing Analytics</h1>
<p class="muted">Report generated __ASOF__ · SAST (UTC+2) · Verified snapshots only</p><nav class="topnav" aria-label="Dashboard sections"><a href="#channels">Platform overview</a><a href="#insights">Views insights</a><a href="#performance">Post performance</a><a href="#health">Collection health</a><a href="#methodology">Data quality</a></nav></div><span class="pill">● READ-ONLY REPORTING</span></div>
<div class="section-head"><div><div class="eyebrow">OVERVIEW</div><h2>At a glance</h2></div><p class="muted">Public aggregate social metrics · no estimates</p></div><div class="grid">__CARDS__</div>
<section id="channels"><div class="section-head"><div><div class="eyebrow">CHANNELS</div><h2>Platform performance</h2></div></div><div class="platform-layout">__PLATFORMS__</div></section>
<section id="insights"><div class="section-head"><div><div class="eyebrow">INSIGHTS</div><h2>Views & data confidence</h2></div></div><div class="analysis-grid"><article class="reach-card"><h3>Facebook post views</h3><p class="muted">__REACH_NOTE__</p>__REACH_BARS__</article><article class="quality-card"><h3>Reporting confidence</h3><p>__QUALITY__</p><p><strong>Interpretation:</strong> N/A means a metric has not been measured, not that its value is zero. Coverage is shown alongside every aggregate.</p><p><strong>Freshness:</strong> This is a build-time snapshot. Changes to underlying data require a new successful collection and deployment.</p></article></div></section>
<section id="health"><div class="section-head"><div><div class="eyebrow">COLLECTION HEALTH</div><h2>Reporting source health</h2></div><p class="muted">Evaluated at report generation, not live monitoring</p></div><div class="health-panel">__HEALTH__<div class="tracking-stats"><span>Tracked last 7 days: __WEEK__</span><span>Tracked last 30 days: __MONTH__</span><span>Only verified source records counted</span></div></div></section>
<section id="performance"><div class="section-head"><div><div class="eyebrow">POSTS</div><h2>Publication performance</h2></div><p class="muted">Latest 90 verified posts</p></div><div class="report-bar"><p class="muted">Facebook latest metrics: __FB_SYNC__ · Instagram latest metrics: __IG_SYNC__ · Telegram latest metrics: __TG_SYNC__ · LinkedIn latest metrics: __LI_SYNC__ · X latest metrics: __X_SYNC__</p></div>
<div class="cards series-cards">__SERIES__</div>
<div class="table-scroll" role="region" aria-label="Verified publication performance table" tabindex="0"><table><thead><tr>
<th>Platform</th><th>Post name</th><th>Published SAST</th><th>Scheduled SAST</th>
<th title="Facebook: unique media viewers. Instagram, LinkedIn and X: reach where supported. Telegram: unavailable. These are separate provider metrics.">Unique audience</th><th>Views</th><th>Impressions</th><th>Interactions</th><th>Likes / reactions</th><th>Comments</th><th>Shares</th><th>Saves</th><th>Reposts</th><th>Clicks</th><th>Age</th><th>Metrics sync</th><th>Source</th>
</tr></thead><tbody>__ROWS__</tbody></table></div><p class="status-note">Unique audience = Facebook unique viewers / Instagram, LinkedIn and X reach where supported. Telegram views are approximate and include forwarded copies; unique audience is unavailable. Views and impressions are distinct provider measurements. LinkedIn and X clicks are post clicks, not verified website visits. N/A means unavailable, not zero. * Facebook returned zero Unique viewers despite nonzero Views; this is an audience-reporting discrepancy. Off-slot posts are labeled.</p></section>
<section id="methodology"><div class="section-head"><div><div class="eyebrow">TRANSPARENCY</div><h2>Measurement status</h2></div></div><div class="measurement">Facebook receives read-only Graph snapshots from verified publication receipts.
Facebook Unique viewers uses post_total_media_view_unique; Views uses post_media_view. The old Facebook reach metric is deprecated and is not substituted with total views.
Instagram uses Buffer automatic delivery receipts and read-only metrics; stored historical feed-post snapshots remain visible. LinkedIn uses verified Buffer company-page receipts and read-only post metrics, with impressions, reach, reactions, comments, reposts and clicks kept distinct. Buffer metrics refresh daily and can lag by 24 hours. Buffer zero-filled values cannot distinguish unreported measurements, so ambiguous zeros stay N/A. Telegram tracks verified publication receipts and public post view counters. Telegram reach, unique viewers, interactions and comments are unavailable from this source. X uses verified Buffer profile receipts and Buffer-normalized post metrics: impressions, reactions (displayed as likes), comments, reposts and clicks when supplied. Buffer metrics refresh daily and may lag by up to 24 hours; the post-metrics API is experimental. Zero-filled values stay N/A when their meaning is ambiguous. Website UTM sessions and backend-verified completed swaps
are not connected. Missing and unsupported counts show N/A, not zero.
Only posts aged 24+ hours are eligible for mature-post comparisons. Off-slot/manual posts are excluded
from randomized-slot rankings.</div></section>
<footer>Source: CoinoSwap official GitHub + Meta Graph API + Buffer API + stored Metricool snapshots + Telegram public post counters. No social posts can be created from this dashboard.</footer>
</main></body></html>"""
    return (template.replace("__ASOF__",_esc(now.isoformat(timespec="minutes")))
        .replace("__CARDS__",cards).replace("__SERIES__",series_cards).replace("__ROWS__",table_html)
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
    output.write_text(render(posts=posts,now=now),encoding="utf-8")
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
