"""Build tomorrow's hashtag evidence from reviewed samples and existing analytics.

Offline only. The publisher reads completed snapshots and never runs this job.
"""
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from campaign_hashtags import ASSET_TOPICS, GENERAL_TOPICS, BROAD_CANDIDATES, BROAD_BASE, direct_post, evidence_score, broad_hashtag_decision, market_signal, google_trends_signal

SAST = timezone(timedelta(hours=2))
DOCS = Path(__file__).resolve().parents[1] / 'docs'
SOURCE = 'https://github.com/Draztik99/coinoswap/blob/main/docs/'
# Compare one measured interaction and exposure type per platform. Missing
# reactions/likes are unknown, including ambiguous provider zero-fill.
SOURCES = {
    'instagram': ('BUFFER_AUTOMATIC_SENT_READBACK', 'reach', 'likes'),
    'linkedin': ('BUFFER_AUTOMATIC_SENT_READBACK', 'reach', 'reactions'),
    'telegram': ('TELEGRAM_SEND_RESPONSE', 'views', 'reactions'),
    'facebook': ('META_PAGE_PHOTO_READBACK', 'views', 'reactions'),
}
BAD_DATA = (KeyError, TypeError, ValueError, OSError, AttributeError, OverflowError)


def read(path):
    if path.is_symlink() or path.stat().st_size > 1_000_000:
        raise ValueError('Invalid input')
    return json.loads(path.read_text(encoding='utf-8'))


def timestamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError('Missing time zone')
    return stamp.astimezone(SAST)


def sample(platform, post, observed, effective):
    url = post['url']
    account = post['account'].strip().lower().lstrip('@')
    published = date.fromisoformat(post['published_on'])
    if (not direct_post(platform, url) or not re.fullmatch(r'[a-z0-9_.-]{1,100}', account)
            or 'coinoswap' in account or not effective - timedelta(days=30) <= published <= observed
            or type(post['relevant']) is not bool or type(post['spam']) is not bool):
        return None
    parts = urlsplit(url)
    path = parts.path.rstrip('/')
    if parts.port is not None or parts.fragment or parts.query or 'coinoswap' in path.lower():
        return None
    # Deduplicate link aliases and never accept a second account for the same post.
    identity = path
    if platform == 'linkedin':
        match = re.fullmatch(r'/posts/([^_/]+)_.+?-activity-(\d+)-[\w-]+', path)
        if match:
            if match[1].lower() != account:
                return None
            identity = match[2]
        elif path.startswith('/feed/update/urn:li:'):
            identity = path.split(':')[-1]
        else:
            return None
    elif platform == 'telegram':
        identity = path.removeprefix('/s/').lstrip('/').lower()
        if identity.split('/')[0] != account:
            return None
    elif platform == 'instagram':
        identity = path.split('/')[-1]
    else:
        identity = path.split('/')[-1]
        if '/posts/' in path and path.split('/')[1].lower() != account:
            return None
    return identity, dict(url=url, account=account, published_on=published.isoformat(),
                          relevant=post['relevant'], spam=post['spam'])


def reviewed(docs, today):
    """Rebuild from original observation dates. Never refresh old samples by copying them."""
    groups = defaultdict(dict)
    effective = today + timedelta(days=1)
    for offset in range(14):
        observed = today - timedelta(days=offset)
        path = docs / 'hashtag-reviews' / f'{observed}.json'
        if not path.exists():
            continue
        data = read(path)
        if (data['schema'] != 1 or data['observed_on'] != str(observed)
                or data['method'] not in ('public_post_sample', 'native_search_sample')):
            raise ValueError('Invalid dated review')
        for row in data['records']:
            platform, campaign, asset, tag = (row[k] for k in ('platform','campaign','asset','tag'))
            candidates = (*ASSET_TOPICS[asset], 'Crypto') if asset else GENERAL_TOPICS
            if (platform not in SOURCES or campaign not in ('daily-rates','why-swap')
                    or (campaign == 'why-swap' and not asset) or tag not in candidates):
                raise ValueError('Unexpected campaign or hashtag')
            key = (platform, campaign, asset, tag, data['method'])
            for post in row['posts']:
                parsed = sample(platform, post, observed, effective)
                if parsed:
                    identity, clean = parsed
                    groups[key].setdefault(identity, clean)
    return [dict(platform=p, campaign=c, asset=a, tag=t, method=m, posts=list(posts.values()))
            for (p,c,a,t,m), posts in sorted(groups.items())]


def receipt_tags(docs, series, platform, receipt):
    caption = receipt.get('telegram_caption_html' if platform == 'telegram' else 'caption')
    if platform == 'facebook':
        # Only match the exact dated, verified source manifest. Never regenerate copy.
        day = receipt['date_sast']
        path = docs / series / f'{day}.json'
        if series == 'why-swap':
            key = receipt['coin_key']
            if not re.fullmatch(r'\d+-[A-Z0-9]+', key):
                return None
            path = docs / series / 'assets' / f'{day}-{key}.json'
        manifest = read(path)
        if (manifest['date_sast'] != day or manifest['status'] != 'VALIDATED'
                or manifest['image']['sha256'] != receipt['source_image_sha256']):
            return None
        caption = manifest['caption']
    if not isinstance(caption, str) or not caption.strip():
        return None
    tags = sorted(set(re.findall(r'(?<!\S)#([A-Za-z0-9_]{1,30})\b', caption.lower())))
    text = re.sub(r'<[^>]+>', '', caption)
    broad = series == 'daily-rates' and (
        (platform == 'facebook' and '$BTC, $ETH and $XMR.' in text)
        or (platform != 'facebook' and all(re.search(r'(?m)^• '+name+r':\s',text)
                                           for name in ('Bitcoin','Ethereum','Monero'))))
    return tags, broad


def receipts(docs, today):
    verified = {}
    for platform, (verification, _, _) in SOURCES.items():
        for series in ('daily-rates', 'why-swap'):
            for path in sorted((docs / series / f'{platform}-publications').glob('*.json')):
                try:
                    row = read(path)
                    published = timestamp(row['published_at_sast'])
                    url = row['public_url']
                    if (row['status'] != 'PUBLISHED' or row['verification'] != verification
                            or row.get('platform', 'facebook') != platform or not direct_post(platform, url)
                            or row['date_sast'] != str(published.date())
                            or not 0 <= (today - published.date()).days < 30):
                        continue
                    tagged = receipt_tags(docs, series, platform, row)
                    if tagged is None:
                        continue
                    pid = ('buffer:' + row['buffer_post_id'] if platform in ('instagram','linkedin')
                           else str(row['provider_post_id']))
                    verified[platform, series, pid, url, published] = tagged
                except BAD_DATA:
                    continue
    return verified


def owned_posts(docs, now):
    verified = receipts(docs, now.date())
    best = {}
    for folder in ('instagram-buffer', 'linkedin-buffer', 'facebook', 'telegram'):
        for path in sorted((docs / 'social-analytics/snapshots' / folder).rglob('*.json')):
            try:
                row = read(path)
                platform, url = row['platform'], row['public_url']
                if platform != folder.removesuffix('-buffer'):
                    continue
                series = row['campaign_key'].replace('_', '-')
                published = timestamp(row['published_at_sast'])
                tags, broad = verified[platform, series, str(row['provider_post_id']), url, published]
                collected = timestamp(row['collected_at_sast'])
                age = (collected - published).total_seconds() / 3600
                fetched = timestamp(row.get('fetched_at_sast', row['collected_at_sast']))
                if not 20 <= age <= 28 or not collected <= fetched <= now:
                    continue
                _, metric, action = SOURCES[platform]
                exposure, count = row['metrics'][metric], row['metrics'][action]
                if type(exposure) is not int or exposure <= 0 or type(count) is not int or count < 0:
                    continue
                distance = abs(age - 24)
                if url in best and best[url][0] <= distance:
                    continue
                best[url] = distance, dict(platform=platform, campaign=series, url=url,
                    published_on=str(published.date()), tags=tags, broad=broad, age_hours=round(age, 4),
                    metric=metric, exposure=exposure, interaction_metric=action, interactions=count,
                    source=SOURCE + path.relative_to(docs).as_posix())
            except BAD_DATA:
                continue
    return [best[url][1] for url in sorted(best)]


def build(docs, now):
    today = now.astimezone(SAST).date()
    effective = today + timedelta(days=1)
    rows = reviewed(docs, today)
    owned = owned_posts(docs, now)
    # Only broad recurring market posts are comparable for the new trials.
    # Do not compare one-off assets or multi-tag combinations to single-tag trials.
    baseline = {tag.lower() for tag in BROAD_BASE}
    broad_owned = [item for item in owned if item['broad'] and item['campaign']=='daily-rates'
                   and baseline <= set(item['tags'])
                   and set(item['tags']) <= baseline | {tag.lower() for tag in BROAD_CANDIDATES}
                   and len(item['tags']) <= len(baseline)+1]
    for row in rows:
        row['performance'] = []
        if row['campaign']=='daily-rates' and not row['asset']:
            row['performance'] = [
                dict(item, group='with' if row['tag'].lower() in item['tags'] else 'without')
                for item in broad_owned if item['platform']==row['platform']
                and set(item['tags']) <= baseline | {row['tag'].lower()}
            ]
    for platform in SOURCES:
        for tag in BROAD_CANDIDATES:
            comparisons = [dict(item,group='with' if tag.lower() in item['tags'] else 'without')
                           for item in broad_owned if item['platform']==platform
                           and set(item['tags']) <= baseline | {tag.lower()}]
            if comparisons:
                rows.append(dict(platform=platform,campaign='daily-rates',asset='',tag=tag,
                                 method='owned_broad_performance',posts=[],performance=comparisons))
    return dict(schema=1, observed_on=str(today), effective_from=str(effective),
                records=rows, owned_posts=owned)


def refresh(docs, now):
    target = docs / 'hashtag-evidence' / f'{now.astimezone(SAST).date() + timedelta(days=1)}.json'
    if target.exists():
        print('Already recorded', target.name)
        return
    snapshot = build(docs, now)
    payload = json.dumps(snapshot, indent=2, ensure_ascii=False) + '\n'
    if len(payload.encode()) > 1_000_000:
        raise ValueError('Snapshot exceeds selector limit')
    effective = date.fromisoformat(snapshot['effective_from'])
    for platform in SOURCES:
        rows = [r for r in snapshot['records'] if r['platform'] == platform]
        eligible = sum(evidence_score(r, platform, r['campaign'], r['asset'], r['tag'], effective)
                       is not None for r in rows)
        own = sum(item['platform'] == platform for item in snapshot['owned_posts'])
        print(f'{platform}: {sum(len(r["posts"]) for r in rows)} public observations, '
              f'{eligible} eligible topics, {own} comparable owned posts')
        tag, reason = broad_hashtag_decision(platform,effective,rows,
                                             market_signal(effective,docs/'hashtag-market'),
                                             google_trends_signal(effective,docs/'hashtag-google-trends'))
        print(f'{platform}: broad-market option {tag or "baseline only"}; basis={reason}. '
              'Search-interest and contextual trials are not verified social popularity.')
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('x', encoding='utf-8') as out:
        out.write(payload)


if __name__ == '__main__':
    refresh(DOCS, datetime.now(SAST))
