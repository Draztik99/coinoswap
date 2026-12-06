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
                   'comments': 'comments', 'shares': 'shares', 'saves': 'saves', 'likes': 'likes'}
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


def collect(*, docs=ROOT / 'docs', now=None, api=None):
    now = now or datetime.now(SAST)
    records = load_records(docs)
    if not records:
        return {'status': 'NO_VERIFIED_BUFFER_POSTS', 'records': 0, 'snapshots': 0}
    api = api or Buffer()
    channel = api.target()
    if 'viewInsights' not in channel.get('allowedActions', []):
        raise Block('Instagram insights access unavailable')
    # Fetch a month's status/metrics in one bounded paginated batch, not one
    # request per historical post. This keeps the Free plan's API budget usable.
    batch = api.posts(channel, metrics=True, since=(now - timedelta(days=31)).isoformat(),
                      statuses=['scheduled', 'sending', 'sent', 'error'])
    by_id = {post['id']: post for post in batch}
    failed = 0
    count = 0
    for path, row in records:
        try:
            if row['channel_id'] != channel['id'] or row['organization_id'] != channel['organizationId']:
                raise Block('Stored Instagram channel mismatch')
            # Metrics refresh for 30 days; preserve older snapshots without wasting API calls.
            if row['status'] == 'PUBLISHED' and now - datetime.fromisoformat(row['published_at_sast']) > timedelta(days=30):
                continue
            post = by_id.get(row['buffer_post_id'])
            if post is None:
                # Fresh posts may not yet be indexed in the list query. Read the exact verified ID.
                post = api.post(row['buffer_post_id'], metrics=True)
            elif (row['status'] == 'PUBLISHED' and now - datetime.fromisoformat(row['published_at_sast']) < timedelta(hours=24)
                  and not any(isinstance(m, dict) and m.get('unit') == 'count' and isinstance(m.get('value'), (int, float)) and m['value'] > 0 for m in (post.get('metrics') or []))):
                # Bounded exact-post read for recent empty/zero-filled batch results.
                post = api.post(row['buffer_post_id'], metrics=True)
            if not isinstance(post, dict) or post.get('id') != row['buffer_post_id']:
                raise Block('Stored Buffer post identity unavailable')
            delivery.promote(row, post, channel)
            delivery.persist(path, row)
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
    return {'status': 'PARTIAL' if failed else 'COLLECTED', 'records': len(records), 'snapshots': count, 'failures': failed}


if __name__ == '__main__':
    result = collect()
    print(json.dumps(result))
    if result.get('failures'):
        raise SystemExit(1)
