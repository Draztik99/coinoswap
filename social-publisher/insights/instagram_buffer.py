"""Read Buffer Instagram delivery status + metrics; never sends social content."""
from __future__ import annotations
from datetime import datetime, timedelta
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'social-publisher/buffer_instagram'))
from client import Buffer, Block, CHANNEL_ID, ORGANIZATION_ID
spec = importlib.util.spec_from_file_location('buffer_delivery', ROOT / 'social-publisher/buffer_instagram/publisher.py')
delivery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delivery)
from model import SAST, FIELDS, AnalyticsError
from post_catalog import FOLDERS, POST_NAMES
from buffer_readback import prioritize, read_post, exact_posts


def load_records(docs):
    records = []
    for key, folder in FOLDERS.items():
        for path in sorted((Path(docs) / folder / 'instagram-publications').glob('*.json')):
            if path.is_symlink() or path.stat().st_size > 64_000:
                raise AnalyticsError('invalid Instagram Buffer record')
            row = json.loads(path.read_text())
            if (row.get('platform') != 'instagram' or row.get('provider') != 'Buffer'
                    or row.get('status') not in ('ACCEPTED', 'PUBLISHED', 'FAILED')
                    or row.get('channel_id') != CHANNEL_ID or row.get('organization_id') != ORGANIZATION_ID
                    or row.get('campaign_key') != key or path.stem != row.get('date_sast')
                    or not re.fullmatch(r'[a-zA-Z0-9_-]{6,100}', row.get('buffer_post_id', ''))):
                raise AnalyticsError('Instagram Buffer record identity mismatch')
            records.append((path, row))
    return records


def verified_receipts(docs):
    output = []
    for path, row in load_records(docs):
        if row['status'] != 'PUBLISHED':
            continue
        if row.get('verification') != 'BUFFER_AUTOMATIC_SENT_READBACK':
            raise AnalyticsError('Instagram delivery not verified')
        try:
            stamp = datetime.fromisoformat(row['published_at_sast'])
            if stamp.utcoffset() is None:
                raise ValueError()
            delivery.instagram_url(row.get('public_url'))
        except (KeyError, ValueError, Block):
            raise AnalyticsError('Instagram receipt timestamp/permalink invalid') from None
        output.append(dict(row, provider_post_id='buffer:' + row['buffer_post_id'],
                           source_receipt=str(path), post_name=POST_NAMES[row['campaign_key']]))
    return output


def verify_published_insights(row, post, channel):
    """Read metrics on an already verified publication, without rewriting its receipt.

    Captions and assets may be edited or normalized after publication. Analytics
    attribution instead requires the original verified ID, channel, sent time
    and native permalink to match. Initial publication verification remains strict.
    """
    if (row.get('status')!='PUBLISHED'
            or row.get('verification')!='BUFFER_AUTOMATIC_SENT_READBACK'
            or row.get('channel_id')!=CHANNEL_ID or row.get('organization_id')!=ORGANIZATION_ID
            or channel.get('id')!=CHANNEL_ID or channel.get('organizationId')!=ORGANIZATION_ID
            or post.get('id')!=row.get('buffer_post_id')
            or post.get('channelId')!=CHANNEL_ID
            or post.get('schedulingType')!='automatic' or post.get('status')!='sent'):
        raise Block('Verified Instagram analytics identity mismatch')
    try:
        sent=datetime.fromisoformat(post['sentAt'].replace('Z','+00:00'))
        original=datetime.fromisoformat(row['published_at_sast'])
        if sent.utcoffset() is None or original.utcoffset() is None:
            raise ValueError()
        if sent.astimezone(SAST).isoformat(timespec='seconds')!=original.astimezone(SAST).isoformat(timespec='seconds'):
            raise ValueError()
        if original.astimezone(SAST).date().isoformat()!=row['date_sast']:
            raise ValueError()
        if delivery.instagram_url(post.get('externalLink'))!=delivery.instagram_url(row.get('public_url')):
            raise ValueError()
    except (ValueError,TypeError,KeyError,AttributeError,Block):
        raise Block('Verified Instagram analytics time or permalink mismatch') from None
    # Do not store current captions or assets. Report drift without exposing text.
    return (post.get('text')!=row.get('caption') or
            [a.get('id') for a in (post.get('assets') or []) if isinstance(a,dict)]!=[row.get('buffer_asset_id')])


def snapshot(row, post, now):
    metrics = {field: None for field in FIELDS}
    observed = post.get('metricsUpdatedAt')
    raw = post.get('metrics')
    if observed:
        parsed = datetime.fromisoformat(observed.replace('Z', '+00:00'))
        if parsed.utcoffset() is None or parsed > now + timedelta(minutes=1):
            raise AnalyticsError('invalid Buffer metric timestamp')
    # Buffer zero-fills unreported network values, so zero is ambiguous. Keep
    # original values in raw_metrics, but show unconfirmed zero values as N/A.
    if observed and isinstance(raw, list):
        mapping = {'views': 'views', 'reach': 'reach', 'reactions': 'likes',
                   'comments': 'comments', 'shares': 'shares', 'saves': 'saves', 'likes': 'likes',
                   'linkClicks': 'link_clicks'}
        for item in raw:
            if item.get('type') not in mapping or item.get('unit') != 'count':
                continue
            value = item.get('value')
            if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value < 0 or int(value) != value:
                raise AnalyticsError('invalid Buffer metric value')
            metrics[mapping[item['type']]] = int(value) if value > 0 else None
        if all(metrics[name] is not None for name in ('likes', 'comments', 'shares', 'saves')):
            metrics['interactions'] = sum(metrics[name] for name in ('likes', 'comments', 'shares', 'saves'))
    result = {key: row[key] for key in ('campaign_key', 'post_name', 'date_sast', 'published_at_sast', 'public_url')}
    result.update(schema_version=1, platform='instagram', provider_post_id='buffer:' + row['buffer_post_id'],
        buffer_post_id=row['buffer_post_id'], collected_at_sast=(datetime.fromisoformat(observed.replace('Z', '+00:00')).astimezone(SAST).isoformat(timespec='seconds') if observed else None),
        fetched_at_sast=now.astimezone(SAST).isoformat(timespec='seconds'),
        source='Buffer API / verified automatic Instagram publication', metrics=metrics,
        raw_metrics=raw, metric_status=('partial' if any(v is not None for v in metrics.values()) else ('awaiting_initial_sync' if now - datetime.fromisoformat(row['published_at_sast']) < timedelta(hours=24) else 'metrics_unavailable')),
        metric_note='Daily provider refresh. Zero-filled Buffer values are ambiguous and remain N/A; raw provider values retained.')
    return result


def collect(*, docs=ROOT / 'docs', now=None, api=None, verified_channel=None, exact_batches=None):
    now = now or datetime.now(SAST)
    records = load_records(docs)
    if not records:
        return {'status': 'NO_VERIFIED_BUFFER_POSTS', 'records': 0, 'snapshots': 0}
    api = api or Buffer()
    channel = verified_channel if verified_channel is not None else api.target()
    if 'viewInsights' not in channel.get('allowedActions', []):
        raise Block('Instagram insights access unavailable')
    # Fetch a month's status/metrics in one bounded paginated batch, not one
    # request per historical post. This keeps the Free plan's API budget usable.
    exact=exact_batches is not None
    deferred_count=0
    if exact:
        by_id,batch_failures,deferred_count=exact_posts(api,records,now,max_batches=exact_batches)
    else:
        batch = api.posts(channel, metrics=True, since=(now - timedelta(days=31)).isoformat(),
                          statuses=['scheduled', 'sending', 'sent', 'error'])
        by_id = {post['id']: post for post in batch}
    failed = 0
    count = 0
    verified=0
    for path, row in prioritize(records,by_id):
        if exact and row['status']=='FAILED':
            continue
        if exact and row['buffer_post_id'] not in by_id:
            continue # already counted as missing or deferred by exact-ID reader
        try:
            if row['channel_id'] != channel['id'] or row['organization_id'] != channel['organizationId']:
                raise Block('Stored Instagram channel mismatch')
            # Metrics refresh for 30 days; preserve older snapshots without wasting API calls.
            if row['status'] == 'PUBLISHED' and now - datetime.fromisoformat(row['published_at_sast']) > timedelta(days=30):
                continue
            if exact:
                post,deferred=by_id[row['buffer_post_id']],False
            else:
                post, deferred = read_post(api,row,by_id.get(row['buffer_post_id']),now,grace_hours=24)
            if deferred:
                failed += 1
                print('Instagram optional metrics retry deferred; verified batch retained')
            if not isinstance(post, dict) or post.get('id') != row['buffer_post_id']:
                raise Block('Stored Buffer post identity unavailable')
            if row['status']=='PUBLISHED':
                if verify_published_insights(row,post,channel):
                    print('Verified Instagram publication content differs; stable analytics identity matched; receipt preserved')
            else:
                delivery.promote(row, post, channel)
                delivery.persist(path, row)
            verified += 1
            if row['status'] == 'FAILED':
                failed += 1
                continue
            if row['status'] != 'PUBLISHED':
                continue
            snap = snapshot(row, post, now)
            if not snap['collected_at_sast']:
                continue  # Receipt shows post; no fabricated fresh metrics timestamp.
            folder = Path(docs) / 'social-analytics/snapshots/instagram-buffer' / row['buffer_post_id']
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / (now.strftime('%Y-%m-%dT%H%M%S') + '.json')
            if not target.exists():
                target.write_text(json.dumps(snap, indent=2) + '\n')
            count += 1
        except Exception as exc:
            failed += 1
            print('Instagram Buffer readback unavailable for ' + row['buffer_post_id'] + ': ' + (str(exc) if isinstance(exc, (Block, AnalyticsError)) else type(exc).__name__))
    failed += (batch_failures+deferred_count) if exact else 0
    return {'status': 'PARTIAL' if failed else 'COLLECTED', 'records': len(records), 'snapshots': count, 'failures': failed, 'verified': verified, 'deferred': deferred_count}


if __name__ == '__main__':
    result = collect()
    print(json.dumps(result))
    if result.get('failures'):
        raise SystemExit(1)
