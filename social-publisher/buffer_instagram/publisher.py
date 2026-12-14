"""Mirror fresh verified sources to @coinoswap Instagram via Buffer, once/day/series.

Post creation is attempted exactly once after a durable Git reservation. Unknown
delivery must be reconciled by reading Buffer, never by creating another post.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timedelta
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import sleep
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from client import Buffer, Block

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'social-publisher'))
sys.path.insert(0, str(ROOT / 'social-publisher/live'))
sys.path.insert(0, str(ROOT / 'social-publisher/telegram'))
sys.path.insert(0, str(ROOT / 'social-publisher/insights'))
from cta import adapt_caption, select_cta
from campaign_urls import ticker_from_key
from tag_ledger import TagReservation, ReservationBlocked
import importlib.util
_spec = importlib.util.spec_from_file_location('telegram_source_validation', ROOT / 'social-publisher/telegram/publisher.py')
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
source_for = _module.source_for

SAST = ZoneInfo('Africa/Johannesburg')
SERIES = {'daily-rates': 'Daily Prices', 'why-swap': 'Why Swap', 'weekly-gainers': 'Weekly Top Gainers'}
KEYS = {'daily-rates': 'daily_rates', 'why-swap': 'why_swap', 'weekly-gainers': 'weekly_gainers'}



def validate_instagram_caption_links(text):
    """Allow only the bare coinoswap.com domain or a link-in-bio reference."""
    url_pattern = re.compile(
        r'(?i)(?:https?://\S+|www\.\S+|\b(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/\S*)?)'
    )
    for match in url_pattern.finditer(text or ''):
        token = match.group(0).rstrip('.,!?;:)]}')
        if token.lower() != 'coinoswap.com':
            raise Block('Instagram captions may use only plain coinoswap.com or a link-in-bio CTA; raw URLs are not clickable')
    if re.search(r'(?i)\butm_[a-z_]+=|copy this campaign', text or ''):
        raise Block('Instagram captions must not contain UTM parameters or copy/paste URL instructions')
    return text


def jpeg_derivative(raw):
    from PIL import Image
    with Image.open(BytesIO(raw)) as image:
        if image.format != 'PNG' or image.width < 640 or not 0.8 <= image.width / image.height <= 1.91:
            raise Block('Approved source is not Instagram feed compatible; no cropping allowed')
        image.load()
        rgba = image.convert('RGBA')
        background = Image.new('RGBA', rgba.size, (0, 0, 0, 255))
        background.alpha_composite(rgba)
        rgb = background.convert('RGB')
        if rgb.width > 1080:
            rgb = rgb.resize((1080, round(rgb.height * 1080 / rgb.width)), Image.Resampling.LANCZOS)
        output = BytesIO()
        rgb.save(output, 'JPEG', quality=95, subsampling=0, optimize=True)
    result = output.getvalue()
    if len(result) > 8_000_000:
        raise Block('Instagram derivative too large')
    return result


def caption_for(audit, series, now, *, context=None):
    if series == 'daily-rates':
        if context is None:
            raise Block('Fresh market context required for Daily Prices')
        from market_context import market_caption, cta_for_day, select_focus
        text = market_caption(context, now).replace(cta_for_day(now.date()), select_cta(now.date(), 'instagram', series), 1)
    elif series == 'why-swap':
        from why_swap import QUEUE, coin_key, caption
        index = next((i for i in range(len(QUEUE)) if coin_key(i)==audit.get('coin_key')),None)
        if index is None:
            raise Block('Unknown Why Swap asset')
        text = caption(index,now.date(),platform='instagram')
    else:
        text = adapt_caption(audit['caption'], now.date(), 'instagram', series, original_cta=audit.get('cta_text'))
    # Instagram caption links are not clickable. Strip every URL and legacy
    # copy/paste instruction, then use only the plain domain or bio CTA.
    text = re.sub(r'(?im)^.*(?:https?://|www\.)\S+.*
    from campaign_hashtags import apply_hashtags
    ticker = ticker_from_key(audit['coin_key']) if series == 'why-swap' else select_focus(context['coins']) if series == 'daily-rates' else None
    ranked = tuple(c.get('symbol','') for c in audit.get('coins', [])) if series == 'weekly-gainers' else ()
    text = apply_hashtags(text, series, ticker=ticker, ranked_assets=ranked, platform='instagram', day=now.date())
    text = validate_instagram_caption_links(text)
    if not text or len(text.encode('utf-16-le')) // 2 > 2200:
        raise Block('Instagram caption exceeds feed limit')
    return text


def instagram_url(value):
    parsed = urlsplit(value or '')
    if (parsed.scheme != 'https' or parsed.netloc not in ('instagram.com', 'www.instagram.com')
            or not re.fullmatch(r'/(?:p|reel)/[A-Za-z0-9_-]+/?', parsed.path)
            or parsed.query or parsed.fragment):
        raise Block('Buffer did not return an Instagram post permalink')
    return value


def validate_post(post, channel, *, caption, asset_id):
    if (post.get('channelId') != channel['id'] or post.get('text') != caption
            or post.get('schedulingType') != 'automatic'
            or [a.get('id') for a in post.get('assets', [])] != [asset_id]):
        raise Block('Buffer post readback identity, caption or image mismatch')


def promote(record, post, channel):
    validate_post(post, channel, caption=record['caption'], asset_id=record['buffer_asset_id'])
    state = post.get('status')
    record['buffer_status'] = state
    if state == 'sent':
        sent = datetime.fromisoformat(post['sentAt'].replace('Z', '+00:00'))
        if sent.utcoffset() is None:
            raise Block('Buffer sent timestamp missing timezone')
        record.update(status='PUBLISHED', verification='BUFFER_AUTOMATIC_SENT_READBACK',
            published_at_sast=sent.astimezone(SAST).isoformat(timespec='seconds'),
            public_url=instagram_url(post.get('externalLink')))
    elif state == 'error':
        record['status'] = 'FAILED'
    elif state in ('scheduled', 'sending'):
        record['status'] = 'ACCEPTED'
    else:
        raise Block('Buffer returned unexpected automatic-post lifecycle state')
    return record


def persist(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.json.tmp')
    temp.write_text(json.dumps(record, indent=2, ensure_ascii=False) + '\n')
    temp.replace(path)


def duplicate(posts, caption, series, day):
    from post_catalog import campaign_key
    for post in posts:
        if post.get('status') == 'draft' and post.get('text', '').startswith('PRIVATE FORMAT CHECK — not scheduled.'):
            continue
        if post.get('text') == caption:
            return True
        stamp = post.get('sentAt') or post.get('dueAt') or post.get('createdAt')
        if not stamp:
            continue
        dt = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        if dt.utcoffset() is None:
            raise Block('Buffer duplicate scan has a naive timestamp')
        if dt.astimezone(SAST).date().isoformat() == day:
            text = post.get('text', '')
            if campaign_key({'caption': text}) == KEYS[series]:
                return True
            if series == 'daily-rates' and re.search(r'crypto market check|(?:Bitcoin|Ethereum|Monero) in focus', text, re.I):
                return True
    return False


def publish(repo, api, channel, series, receipt, source, now, *, context=None):
    from schedule_policy import holiday, repeat_allowed
    if holiday(now): raise Block('holiday blackout')
    if series=='why-swap' and not repeat_allowed(Path(repo)/'docs/why-swap',source[0]['coin_key'],now.date()): raise Block('Why Swap repeat cooldown')
    audit, png, _ = source
    day = receipt['date_sast']
    output = repo / f'docs/{series}/instagram-publications/{day}.json'
    if output.exists():
        print(f'{series}: Instagram receipt exists; skipped')
        return
    tag = f'coinoswap-instagram-buffer-{series}-{day}'
    exists = subprocess.run(['git', 'ls-remote', '--exit-code', '--refs', 'origin', 'refs/tags/' + tag], cwd=repo, capture_output=True, timeout=20)
    if exists.returncode == 0:
        print(f'{series}: Instagram already reserved; no resend')
        return
    if exists.returncode != 2:
        raise Block('Instagram reservation lookup failed')
    caption = validate_instagram_caption_links(caption_for(audit, series, now, context=context))
    posts = api.posts(channel, statuses=['scheduled', 'sending', 'sent', 'draft', 'needs_approval'],
                      since=(now - timedelta(days=1)).isoformat())
    queued = api.posts(channel, statuses=['scheduled', 'sending'])
    if duplicate(posts, caption, series, day):
        raise Block('Matching Instagram content already exists in Buffer; no duplicate created')
    if len(queued) >= 10:
        raise Block('Buffer rolling queue is full; no post created')
    jpeg = jpeg_derivative(png)
    asset_id = api.upload(channel, jpeg, f'coinoswap-{series}-{day}.jpg')
    api.asset(channel, asset_id)
    # Recheck price freshness after uploads and queries, immediately before reserving.
    now = datetime.now(SAST)
    if now.date().isoformat() != day:
        raise Block('Instagram source expired at the SAST date boundary')
    if series == 'daily-rates':
        for coin in ('BTC', 'ETH', 'XMR'):
            for provider in ('coinmarketcap', 'kraken'):
                if provider not in audit['coins'][coin] and receipt.get('mode') != 'INDEPENDENT_INSTAGRAM':
                    continue
                quote = datetime.fromisoformat(audit['coins'][coin][provider]['updated_sast'])
                if not timedelta(0) <= now - quote <= timedelta(minutes=5):
                    raise Block('Daily Prices expired before Instagram delivery; no post created')
    if series == 'weekly-gainers' and receipt.get('mode') == 'INDEPENDENT_INSTAGRAM':
        if not timedelta(0) <= now-datetime.fromisoformat(audit['prepared_at_sast']) <= timedelta(minutes=15):
            raise Block('Weekly Gainers source expired before delivery')
        for coin in audit['coins']:
            if not timedelta(seconds=-60) <= now-datetime.fromisoformat(coin['quote_updated_at']) <= timedelta(minutes=15):
                raise Block('Weekly Gainers quote expired before delivery')
    TagReservation(repo)._reserve_tag(tag, request_id=None)
    post = api.create(channel, caption, asset_id)  # Exactly one creation attempt, no HTTP retry.
    record = dict(status='ACCEPTED', platform='instagram', provider='Buffer', post_name=SERIES[series],
        campaign_key=KEYS[series], date_sast=day, buffer_post_id=post['id'],
        channel_id=channel['id'], organization_id=channel['organizationId'], buffer_asset_id=asset_id,
        caption=caption, source_commit=receipt['source_commit'],
        source_image_sha256=receipt['source_image_sha256'], derivative_sha256=hashlib.sha256(jpeg).hexdigest(),
        reservation_tag=tag, github_run_id=os.getenv('GITHUB_RUN_ID'), upstream_run_id=receipt['github_run_id'],
        created_at_sast=now.isoformat(timespec='seconds'), mode=receipt.get('mode', 'AFTER_VERIFIED_FACEBOOK'))
    if receipt.get('source_audit_path'):
        record['source_audit_path'] = receipt['source_audit_path']
    if audit.get('coin_key'):
        record['coin_key'] = audit['coin_key']
    persist(output, record)  # Save accepted ID even if delivery readback later fails.
    for _ in range(5):
        result = api.post(post['id'])
        promote(record, result, channel)
        persist(output, record)
        if record['status'] == 'PUBLISHED':
            print(f'{series}: confirmed Instagram publication {record["public_url"]}')
            return
        if record['status'] == 'FAILED':
            raise Block('Buffer reports failed Instagram delivery; reservation retained')
        sleep(5)
    raise Block('Buffer accepted content but Instagram delivery is still pending; read-only reconciliation will follow')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--upstream-run', required=True)
    args = parser.parse_args()
    if not re.fullmatch('[0-9]+', args.upstream_run):
        raise Block('Verified upstream run required')
    candidates = []
    for series in SERIES:
        for path in sorted((ROOT / f'docs/{series}/facebook-publications').glob('*.json')):
            receipt = json.loads(path.read_text())
            if str(receipt.get('github_run_id')) != args.upstream_run:
                continue
            now = datetime.now(SAST)
            source = source_for(ROOT, series, receipt, now, args.upstream_run, caption_formatter=lambda text: text)
            if source is None:
                continue
            candidates.append((series, receipt, source))
    # Upstream daily jobs also run as slot checks. Those no-op completions must
    # cost zero Buffer requests and must not exhaust the Free plan API budget.
    if not candidates:
        print('No new fresh verified source in this upstream run; zero Buffer requests, no post.')
        return
    api = Buffer()
    channel = api.target()
    proof = ROOT / 'docs/instagram/draft-check.json'
    check = json.loads(proof.read_text()) if proof.is_file() else {}
    if check.get('channel_id') != channel['id'] or check.get('status') != 'PRIVATE_DRAFT_VERIFIED':
        raise Block('Private image draft validation required before recurring publishing')
    for series, receipt, source in candidates:
        context = None
        if series == 'daily-rates':
            from market_context import fetch_context
            context = fetch_context()
        publish(ROOT, api, channel, series, receipt, source, datetime.now(SAST), context=context)


if __name__ == '__main__':
    try:
        main()
    except (Block, ReservationBlocked, _module.Block) as exc:
        print('::error::' + str(exc))
        raise SystemExit(1)
    except Exception:
        print('::error::Instagram operation failed; inspect the permanent reservation and Buffer before retrying')
        raise SystemExit(1)
, '', text)
    text = re.sub(r'(?im)^.*copy this campaign (?:url|link).*
    from campaign_hashtags import apply_hashtags
    ticker = ticker_from_key(audit['coin_key']) if series == 'why-swap' else select_focus(context['coins']) if series == 'daily-rates' else None
    ranked = tuple(c.get('symbol','') for c in audit.get('coins', [])) if series == 'weekly-gainers' else ()
    text = apply_hashtags(text, series, ticker=ticker, ranked_assets=ranked, platform='instagram', day=now.date())
    if not text or len(text.encode('utf-16-le')) // 2 > 2200:
        raise Block('Instagram caption exceeds feed limit')
    return text


def instagram_url(value):
    parsed = urlsplit(value or '')
    if (parsed.scheme != 'https' or parsed.netloc not in ('instagram.com', 'www.instagram.com')
            or not re.fullmatch(r'/(?:p|reel)/[A-Za-z0-9_-]+/?', parsed.path)
            or parsed.query or parsed.fragment):
        raise Block('Buffer did not return an Instagram post permalink')
    return value


def validate_post(post, channel, *, caption, asset_id):
    if (post.get('channelId') != channel['id'] or post.get('text') != caption
            or post.get('schedulingType') != 'automatic'
            or [a.get('id') for a in post.get('assets', [])] != [asset_id]):
        raise Block('Buffer post readback identity, caption or image mismatch')


def promote(record, post, channel):
    validate_post(post, channel, caption=record['caption'], asset_id=record['buffer_asset_id'])
    state = post.get('status')
    record['buffer_status'] = state
    if state == 'sent':
        sent = datetime.fromisoformat(post['sentAt'].replace('Z', '+00:00'))
        if sent.utcoffset() is None:
            raise Block('Buffer sent timestamp missing timezone')
        record.update(status='PUBLISHED', verification='BUFFER_AUTOMATIC_SENT_READBACK',
            published_at_sast=sent.astimezone(SAST).isoformat(timespec='seconds'),
            public_url=instagram_url(post.get('externalLink')))
    elif state == 'error':
        record['status'] = 'FAILED'
    elif state in ('scheduled', 'sending'):
        record['status'] = 'ACCEPTED'
    else:
        raise Block('Buffer returned unexpected automatic-post lifecycle state')
    return record


def persist(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.json.tmp')
    temp.write_text(json.dumps(record, indent=2, ensure_ascii=False) + '\n')
    temp.replace(path)


def duplicate(posts, caption, series, day):
    from post_catalog import campaign_key
    for post in posts:
        if post.get('status') == 'draft' and post.get('text', '').startswith('PRIVATE FORMAT CHECK — not scheduled.'):
            continue
        if post.get('text') == caption:
            return True
        stamp = post.get('sentAt') or post.get('dueAt') or post.get('createdAt')
        if not stamp:
            continue
        dt = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        if dt.utcoffset() is None:
            raise Block('Buffer duplicate scan has a naive timestamp')
        if dt.astimezone(SAST).date().isoformat() == day:
            text = post.get('text', '')
            if campaign_key({'caption': text}) == KEYS[series]:
                return True
            if series == 'daily-rates' and re.search(r'crypto market check|(?:Bitcoin|Ethereum|Monero) in focus', text, re.I):
                return True
    return False


def publish(repo, api, channel, series, receipt, source, now, *, context=None):
    from schedule_policy import holiday, repeat_allowed
    if holiday(now): raise Block('holiday blackout')
    if series=='why-swap' and not repeat_allowed(Path(repo)/'docs/why-swap',source[0]['coin_key'],now.date()): raise Block('Why Swap repeat cooldown')
    audit, png, _ = source
    day = receipt['date_sast']
    output = repo / f'docs/{series}/instagram-publications/{day}.json'
    if output.exists():
        print(f'{series}: Instagram receipt exists; skipped')
        return
    tag = f'coinoswap-instagram-buffer-{series}-{day}'
    exists = subprocess.run(['git', 'ls-remote', '--exit-code', '--refs', 'origin', 'refs/tags/' + tag], cwd=repo, capture_output=True, timeout=20)
    if exists.returncode == 0:
        print(f'{series}: Instagram already reserved; no resend')
        return
    if exists.returncode != 2:
        raise Block('Instagram reservation lookup failed')
    caption = caption_for(audit, series, now, context=context)
    posts = api.posts(channel, statuses=['scheduled', 'sending', 'sent', 'draft', 'needs_approval'],
                      since=(now - timedelta(days=1)).isoformat())
    queued = api.posts(channel, statuses=['scheduled', 'sending'])
    if duplicate(posts, caption, series, day):
        raise Block('Matching Instagram content already exists in Buffer; no duplicate created')
    if len(queued) >= 10:
        raise Block('Buffer rolling queue is full; no post created')
    jpeg = jpeg_derivative(png)
    asset_id = api.upload(channel, jpeg, f'coinoswap-{series}-{day}.jpg')
    api.asset(channel, asset_id)
    # Recheck price freshness after uploads and queries, immediately before reserving.
    now = datetime.now(SAST)
    if now.date().isoformat() != day:
        raise Block('Instagram source expired at the SAST date boundary')
    if series == 'daily-rates':
        for coin in ('BTC', 'ETH', 'XMR'):
            for provider in ('coinmarketcap', 'kraken'):
                if provider not in audit['coins'][coin] and receipt.get('mode') != 'INDEPENDENT_INSTAGRAM':
                    continue
                quote = datetime.fromisoformat(audit['coins'][coin][provider]['updated_sast'])
                if not timedelta(0) <= now - quote <= timedelta(minutes=5):
                    raise Block('Daily Prices expired before Instagram delivery; no post created')
    if series == 'weekly-gainers' and receipt.get('mode') == 'INDEPENDENT_INSTAGRAM':
        if not timedelta(0) <= now-datetime.fromisoformat(audit['prepared_at_sast']) <= timedelta(minutes=15):
            raise Block('Weekly Gainers source expired before delivery')
        for coin in audit['coins']:
            if not timedelta(seconds=-60) <= now-datetime.fromisoformat(coin['quote_updated_at']) <= timedelta(minutes=15):
                raise Block('Weekly Gainers quote expired before delivery')
    TagReservation(repo)._reserve_tag(tag, request_id=None)
    post = api.create(channel, caption, asset_id)  # Exactly one creation attempt, no HTTP retry.
    record = dict(status='ACCEPTED', platform='instagram', provider='Buffer', post_name=SERIES[series],
        campaign_key=KEYS[series], date_sast=day, buffer_post_id=post['id'],
        channel_id=channel['id'], organization_id=channel['organizationId'], buffer_asset_id=asset_id,
        caption=caption, source_commit=receipt['source_commit'],
        source_image_sha256=receipt['source_image_sha256'], derivative_sha256=hashlib.sha256(jpeg).hexdigest(),
        reservation_tag=tag, github_run_id=os.getenv('GITHUB_RUN_ID'), upstream_run_id=receipt['github_run_id'],
        created_at_sast=now.isoformat(timespec='seconds'), mode=receipt.get('mode', 'AFTER_VERIFIED_FACEBOOK'))
    if receipt.get('source_audit_path'):
        record['source_audit_path'] = receipt['source_audit_path']
    if audit.get('coin_key'):
        record['coin_key'] = audit['coin_key']
    persist(output, record)  # Save accepted ID even if delivery readback later fails.
    for _ in range(5):
        result = api.post(post['id'])
        promote(record, result, channel)
        persist(output, record)
        if record['status'] == 'PUBLISHED':
            print(f'{series}: confirmed Instagram publication {record["public_url"]}')
            return
        if record['status'] == 'FAILED':
            raise Block('Buffer reports failed Instagram delivery; reservation retained')
        sleep(5)
    raise Block('Buffer accepted content but Instagram delivery is still pending; read-only reconciliation will follow')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--upstream-run', required=True)
    args = parser.parse_args()
    if not re.fullmatch('[0-9]+', args.upstream_run):
        raise Block('Verified upstream run required')
    candidates = []
    for series in SERIES:
        for path in sorted((ROOT / f'docs/{series}/facebook-publications').glob('*.json')):
            receipt = json.loads(path.read_text())
            if str(receipt.get('github_run_id')) != args.upstream_run:
                continue
            now = datetime.now(SAST)
            source = source_for(ROOT, series, receipt, now, args.upstream_run, caption_formatter=lambda text: text)
            if source is None:
                continue
            candidates.append((series, receipt, source))
    # Upstream daily jobs also run as slot checks. Those no-op completions must
    # cost zero Buffer requests and must not exhaust the Free plan API budget.
    if not candidates:
        print('No new fresh verified source in this upstream run; zero Buffer requests, no post.')
        return
    api = Buffer()
    channel = api.target()
    proof = ROOT / 'docs/instagram/draft-check.json'
    check = json.loads(proof.read_text()) if proof.is_file() else {}
    if check.get('channel_id') != channel['id'] or check.get('status') != 'PRIVATE_DRAFT_VERIFIED':
        raise Block('Private image draft validation required before recurring publishing')
    for series, receipt, source in candidates:
        context = None
        if series == 'daily-rates':
            from market_context import fetch_context
            context = fetch_context()
        publish(ROOT, api, channel, series, receipt, source, datetime.now(SAST), context=context)


if __name__ == '__main__':
    try:
        main()
    except (Block, ReservationBlocked, _module.Block) as exc:
        print('::error::' + str(exc))
        raise SystemExit(1)
    except Exception:
        print('::error::Instagram operation failed; inspect the permanent reservation and Buffer before retrying')
        raise SystemExit(1)
, '', text)
    text = re.sub(r'(?im)^.*explore coinoswap via the link in our bio.*
    from campaign_hashtags import apply_hashtags
    ticker = ticker_from_key(audit['coin_key']) if series == 'why-swap' else select_focus(context['coins']) if series == 'daily-rates' else None
    ranked = tuple(c.get('symbol','') for c in audit.get('coins', [])) if series == 'weekly-gainers' else ()
    text = apply_hashtags(text, series, ticker=ticker, ranked_assets=ranked, platform='instagram', day=now.date())
    if not text or len(text.encode('utf-16-le')) // 2 > 2200:
        raise Block('Instagram caption exceeds feed limit')
    return text


def instagram_url(value):
    parsed = urlsplit(value or '')
    if (parsed.scheme != 'https' or parsed.netloc not in ('instagram.com', 'www.instagram.com')
            or not re.fullmatch(r'/(?:p|reel)/[A-Za-z0-9_-]+/?', parsed.path)
            or parsed.query or parsed.fragment):
        raise Block('Buffer did not return an Instagram post permalink')
    return value


def validate_post(post, channel, *, caption, asset_id):
    if (post.get('channelId') != channel['id'] or post.get('text') != caption
            or post.get('schedulingType') != 'automatic'
            or [a.get('id') for a in post.get('assets', [])] != [asset_id]):
        raise Block('Buffer post readback identity, caption or image mismatch')


def promote(record, post, channel):
    validate_post(post, channel, caption=record['caption'], asset_id=record['buffer_asset_id'])
    state = post.get('status')
    record['buffer_status'] = state
    if state == 'sent':
        sent = datetime.fromisoformat(post['sentAt'].replace('Z', '+00:00'))
        if sent.utcoffset() is None:
            raise Block('Buffer sent timestamp missing timezone')
        record.update(status='PUBLISHED', verification='BUFFER_AUTOMATIC_SENT_READBACK',
            published_at_sast=sent.astimezone(SAST).isoformat(timespec='seconds'),
            public_url=instagram_url(post.get('externalLink')))
    elif state == 'error':
        record['status'] = 'FAILED'
    elif state in ('scheduled', 'sending'):
        record['status'] = 'ACCEPTED'
    else:
        raise Block('Buffer returned unexpected automatic-post lifecycle state')
    return record


def persist(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.json.tmp')
    temp.write_text(json.dumps(record, indent=2, ensure_ascii=False) + '\n')
    temp.replace(path)


def duplicate(posts, caption, series, day):
    from post_catalog import campaign_key
    for post in posts:
        if post.get('status') == 'draft' and post.get('text', '').startswith('PRIVATE FORMAT CHECK — not scheduled.'):
            continue
        if post.get('text') == caption:
            return True
        stamp = post.get('sentAt') or post.get('dueAt') or post.get('createdAt')
        if not stamp:
            continue
        dt = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        if dt.utcoffset() is None:
            raise Block('Buffer duplicate scan has a naive timestamp')
        if dt.astimezone(SAST).date().isoformat() == day:
            text = post.get('text', '')
            if campaign_key({'caption': text}) == KEYS[series]:
                return True
            if series == 'daily-rates' and re.search(r'crypto market check|(?:Bitcoin|Ethereum|Monero) in focus', text, re.I):
                return True
    return False


def publish(repo, api, channel, series, receipt, source, now, *, context=None):
    from schedule_policy import holiday, repeat_allowed
    if holiday(now): raise Block('holiday blackout')
    if series=='why-swap' and not repeat_allowed(Path(repo)/'docs/why-swap',source[0]['coin_key'],now.date()): raise Block('Why Swap repeat cooldown')
    audit, png, _ = source
    day = receipt['date_sast']
    output = repo / f'docs/{series}/instagram-publications/{day}.json'
    if output.exists():
        print(f'{series}: Instagram receipt exists; skipped')
        return
    tag = f'coinoswap-instagram-buffer-{series}-{day}'
    exists = subprocess.run(['git', 'ls-remote', '--exit-code', '--refs', 'origin', 'refs/tags/' + tag], cwd=repo, capture_output=True, timeout=20)
    if exists.returncode == 0:
        print(f'{series}: Instagram already reserved; no resend')
        return
    if exists.returncode != 2:
        raise Block('Instagram reservation lookup failed')
    caption = caption_for(audit, series, now, context=context)
    posts = api.posts(channel, statuses=['scheduled', 'sending', 'sent', 'draft', 'needs_approval'],
                      since=(now - timedelta(days=1)).isoformat())
    queued = api.posts(channel, statuses=['scheduled', 'sending'])
    if duplicate(posts, caption, series, day):
        raise Block('Matching Instagram content already exists in Buffer; no duplicate created')
    if len(queued) >= 10:
        raise Block('Buffer rolling queue is full; no post created')
    jpeg = jpeg_derivative(png)
    asset_id = api.upload(channel, jpeg, f'coinoswap-{series}-{day}.jpg')
    api.asset(channel, asset_id)
    # Recheck price freshness after uploads and queries, immediately before reserving.
    now = datetime.now(SAST)
    if now.date().isoformat() != day:
        raise Block('Instagram source expired at the SAST date boundary')
    if series == 'daily-rates':
        for coin in ('BTC', 'ETH', 'XMR'):
            for provider in ('coinmarketcap', 'kraken'):
                if provider not in audit['coins'][coin] and receipt.get('mode') != 'INDEPENDENT_INSTAGRAM':
                    continue
                quote = datetime.fromisoformat(audit['coins'][coin][provider]['updated_sast'])
                if not timedelta(0) <= now - quote <= timedelta(minutes=5):
                    raise Block('Daily Prices expired before Instagram delivery; no post created')
    if series == 'weekly-gainers' and receipt.get('mode') == 'INDEPENDENT_INSTAGRAM':
        if not timedelta(0) <= now-datetime.fromisoformat(audit['prepared_at_sast']) <= timedelta(minutes=15):
            raise Block('Weekly Gainers source expired before delivery')
        for coin in audit['coins']:
            if not timedelta(seconds=-60) <= now-datetime.fromisoformat(coin['quote_updated_at']) <= timedelta(minutes=15):
                raise Block('Weekly Gainers quote expired before delivery')
    TagReservation(repo)._reserve_tag(tag, request_id=None)
    post = api.create(channel, caption, asset_id)  # Exactly one creation attempt, no HTTP retry.
    record = dict(status='ACCEPTED', platform='instagram', provider='Buffer', post_name=SERIES[series],
        campaign_key=KEYS[series], date_sast=day, buffer_post_id=post['id'],
        channel_id=channel['id'], organization_id=channel['organizationId'], buffer_asset_id=asset_id,
        caption=caption, source_commit=receipt['source_commit'],
        source_image_sha256=receipt['source_image_sha256'], derivative_sha256=hashlib.sha256(jpeg).hexdigest(),
        reservation_tag=tag, github_run_id=os.getenv('GITHUB_RUN_ID'), upstream_run_id=receipt['github_run_id'],
        created_at_sast=now.isoformat(timespec='seconds'), mode=receipt.get('mode', 'AFTER_VERIFIED_FACEBOOK'))
    if receipt.get('source_audit_path'):
        record['source_audit_path'] = receipt['source_audit_path']
    if audit.get('coin_key'):
        record['coin_key'] = audit['coin_key']
    persist(output, record)  # Save accepted ID even if delivery readback later fails.
    for _ in range(5):
        result = api.post(post['id'])
        promote(record, result, channel)
        persist(output, record)
        if record['status'] == 'PUBLISHED':
            print(f'{series}: confirmed Instagram publication {record["public_url"]}')
            return
        if record['status'] == 'FAILED':
            raise Block('Buffer reports failed Instagram delivery; reservation retained')
        sleep(5)
    raise Block('Buffer accepted content but Instagram delivery is still pending; read-only reconciliation will follow')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--upstream-run', required=True)
    args = parser.parse_args()
    if not re.fullmatch('[0-9]+', args.upstream_run):
        raise Block('Verified upstream run required')
    candidates = []
    for series in SERIES:
        for path in sorted((ROOT / f'docs/{series}/facebook-publications').glob('*.json')):
            receipt = json.loads(path.read_text())
            if str(receipt.get('github_run_id')) != args.upstream_run:
                continue
            now = datetime.now(SAST)
            source = source_for(ROOT, series, receipt, now, args.upstream_run, caption_formatter=lambda text: text)
            if source is None:
                continue
            candidates.append((series, receipt, source))
    # Upstream daily jobs also run as slot checks. Those no-op completions must
    # cost zero Buffer requests and must not exhaust the Free plan API budget.
    if not candidates:
        print('No new fresh verified source in this upstream run; zero Buffer requests, no post.')
        return
    api = Buffer()
    channel = api.target()
    proof = ROOT / 'docs/instagram/draft-check.json'
    check = json.loads(proof.read_text()) if proof.is_file() else {}
    if check.get('channel_id') != channel['id'] or check.get('status') != 'PRIVATE_DRAFT_VERIFIED':
        raise Block('Private image draft validation required before recurring publishing')
    for series, receipt, source in candidates:
        context = None
        if series == 'daily-rates':
            from market_context import fetch_context
            context = fetch_context()
        publish(ROOT, api, channel, series, receipt, source, datetime.now(SAST), context=context)


if __name__ == '__main__':
    try:
        main()
    except (Block, ReservationBlocked, _module.Block) as exc:
        print('::error::' + str(exc))
        raise SystemExit(1)
    except Exception:
        print('::error::Instagram operation failed; inspect the permanent reservation and Buffer before retrying')
        raise SystemExit(1)
, '', text)
    text = re.sub(r'\n[ \t]*\n(?:[ \t]*\n)+', '\n\n', text).strip()
    target_ticker = ticker_from_key(audit['coin_key']) if series == 'why-swap' else None
    label = ('Swap for ' + target_ticker + '. ') if target_ticker else ''
    text += '\n\n' + label + 'Explore CoinoSwap at coinoswap.com.'
    from campaign_hashtags import apply_hashtags
    ticker = ticker_from_key(audit['coin_key']) if series == 'why-swap' else select_focus(context['coins']) if series == 'daily-rates' else None
    ranked = tuple(c.get('symbol','') for c in audit.get('coins', [])) if series == 'weekly-gainers' else ()
    text = apply_hashtags(text, series, ticker=ticker, ranked_assets=ranked, platform='instagram', day=now.date())
    if not text or len(text.encode('utf-16-le')) // 2 > 2200:
        raise Block('Instagram caption exceeds feed limit')
    return text


def instagram_url(value):
    parsed = urlsplit(value or '')
    if (parsed.scheme != 'https' or parsed.netloc not in ('instagram.com', 'www.instagram.com')
            or not re.fullmatch(r'/(?:p|reel)/[A-Za-z0-9_-]+/?', parsed.path)
            or parsed.query or parsed.fragment):
        raise Block('Buffer did not return an Instagram post permalink')
    return value


def validate_post(post, channel, *, caption, asset_id):
    if (post.get('channelId') != channel['id'] or post.get('text') != caption
            or post.get('schedulingType') != 'automatic'
            or [a.get('id') for a in post.get('assets', [])] != [asset_id]):
        raise Block('Buffer post readback identity, caption or image mismatch')


def promote(record, post, channel):
    validate_post(post, channel, caption=record['caption'], asset_id=record['buffer_asset_id'])
    state = post.get('status')
    record['buffer_status'] = state
    if state == 'sent':
        sent = datetime.fromisoformat(post['sentAt'].replace('Z', '+00:00'))
        if sent.utcoffset() is None:
            raise Block('Buffer sent timestamp missing timezone')
        record.update(status='PUBLISHED', verification='BUFFER_AUTOMATIC_SENT_READBACK',
            published_at_sast=sent.astimezone(SAST).isoformat(timespec='seconds'),
            public_url=instagram_url(post.get('externalLink')))
    elif state == 'error':
        record['status'] = 'FAILED'
    elif state in ('scheduled', 'sending'):
        record['status'] = 'ACCEPTED'
    else:
        raise Block('Buffer returned unexpected automatic-post lifecycle state')
    return record


def persist(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.json.tmp')
    temp.write_text(json.dumps(record, indent=2, ensure_ascii=False) + '\n')
    temp.replace(path)


def duplicate(posts, caption, series, day):
    from post_catalog import campaign_key
    for post in posts:
        if post.get('status') == 'draft' and post.get('text', '').startswith('PRIVATE FORMAT CHECK — not scheduled.'):
            continue
        if post.get('text') == caption:
            return True
        stamp = post.get('sentAt') or post.get('dueAt') or post.get('createdAt')
        if not stamp:
            continue
        dt = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        if dt.utcoffset() is None:
            raise Block('Buffer duplicate scan has a naive timestamp')
        if dt.astimezone(SAST).date().isoformat() == day:
            text = post.get('text', '')
            if campaign_key({'caption': text}) == KEYS[series]:
                return True
            if series == 'daily-rates' and re.search(r'crypto market check|(?:Bitcoin|Ethereum|Monero) in focus', text, re.I):
                return True
    return False


def publish(repo, api, channel, series, receipt, source, now, *, context=None):
    from schedule_policy import holiday, repeat_allowed
    if holiday(now): raise Block('holiday blackout')
    if series=='why-swap' and not repeat_allowed(Path(repo)/'docs/why-swap',source[0]['coin_key'],now.date()): raise Block('Why Swap repeat cooldown')
    audit, png, _ = source
    day = receipt['date_sast']
    output = repo / f'docs/{series}/instagram-publications/{day}.json'
    if output.exists():
        print(f'{series}: Instagram receipt exists; skipped')
        return
    tag = f'coinoswap-instagram-buffer-{series}-{day}'
    exists = subprocess.run(['git', 'ls-remote', '--exit-code', '--refs', 'origin', 'refs/tags/' + tag], cwd=repo, capture_output=True, timeout=20)
    if exists.returncode == 0:
        print(f'{series}: Instagram already reserved; no resend')
        return
    if exists.returncode != 2:
        raise Block('Instagram reservation lookup failed')
    caption = caption_for(audit, series, now, context=context)
    posts = api.posts(channel, statuses=['scheduled', 'sending', 'sent', 'draft', 'needs_approval'],
                      since=(now - timedelta(days=1)).isoformat())
    queued = api.posts(channel, statuses=['scheduled', 'sending'])
    if duplicate(posts, caption, series, day):
        raise Block('Matching Instagram content already exists in Buffer; no duplicate created')
    if len(queued) >= 10:
        raise Block('Buffer rolling queue is full; no post created')
    jpeg = jpeg_derivative(png)
    asset_id = api.upload(channel, jpeg, f'coinoswap-{series}-{day}.jpg')
    api.asset(channel, asset_id)
    # Recheck price freshness after uploads and queries, immediately before reserving.
    now = datetime.now(SAST)
    if now.date().isoformat() != day:
        raise Block('Instagram source expired at the SAST date boundary')
    if series == 'daily-rates':
        for coin in ('BTC', 'ETH', 'XMR'):
            for provider in ('coinmarketcap', 'kraken'):
                if provider not in audit['coins'][coin] and receipt.get('mode') != 'INDEPENDENT_INSTAGRAM':
                    continue
                quote = datetime.fromisoformat(audit['coins'][coin][provider]['updated_sast'])
                if not timedelta(0) <= now - quote <= timedelta(minutes=5):
                    raise Block('Daily Prices expired before Instagram delivery; no post created')
    if series == 'weekly-gainers' and receipt.get('mode') == 'INDEPENDENT_INSTAGRAM':
        if not timedelta(0) <= now-datetime.fromisoformat(audit['prepared_at_sast']) <= timedelta(minutes=15):
            raise Block('Weekly Gainers source expired before delivery')
        for coin in audit['coins']:
            if not timedelta(seconds=-60) <= now-datetime.fromisoformat(coin['quote_updated_at']) <= timedelta(minutes=15):
                raise Block('Weekly Gainers quote expired before delivery')
    TagReservation(repo)._reserve_tag(tag, request_id=None)
    post = api.create(channel, caption, asset_id)  # Exactly one creation attempt, no HTTP retry.
    record = dict(status='ACCEPTED', platform='instagram', provider='Buffer', post_name=SERIES[series],
        campaign_key=KEYS[series], date_sast=day, buffer_post_id=post['id'],
        channel_id=channel['id'], organization_id=channel['organizationId'], buffer_asset_id=asset_id,
        caption=caption, source_commit=receipt['source_commit'],
        source_image_sha256=receipt['source_image_sha256'], derivative_sha256=hashlib.sha256(jpeg).hexdigest(),
        reservation_tag=tag, github_run_id=os.getenv('GITHUB_RUN_ID'), upstream_run_id=receipt['github_run_id'],
        created_at_sast=now.isoformat(timespec='seconds'), mode=receipt.get('mode', 'AFTER_VERIFIED_FACEBOOK'))
    if receipt.get('source_audit_path'):
        record['source_audit_path'] = receipt['source_audit_path']
    if audit.get('coin_key'):
        record['coin_key'] = audit['coin_key']
    persist(output, record)  # Save accepted ID even if delivery readback later fails.
    for _ in range(5):
        result = api.post(post['id'])
        promote(record, result, channel)
        persist(output, record)
        if record['status'] == 'PUBLISHED':
            print(f'{series}: confirmed Instagram publication {record["public_url"]}')
            return
        if record['status'] == 'FAILED':
            raise Block('Buffer reports failed Instagram delivery; reservation retained')
        sleep(5)
    raise Block('Buffer accepted content but Instagram delivery is still pending; read-only reconciliation will follow')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--upstream-run', required=True)
    args = parser.parse_args()
    if not re.fullmatch('[0-9]+', args.upstream_run):
        raise Block('Verified upstream run required')
    candidates = []
    for series in SERIES:
        for path in sorted((ROOT / f'docs/{series}/facebook-publications').glob('*.json')):
            receipt = json.loads(path.read_text())
            if str(receipt.get('github_run_id')) != args.upstream_run:
                continue
            now = datetime.now(SAST)
            source = source_for(ROOT, series, receipt, now, args.upstream_run, caption_formatter=lambda text: text)
            if source is None:
                continue
            candidates.append((series, receipt, source))
    # Upstream daily jobs also run as slot checks. Those no-op completions must
    # cost zero Buffer requests and must not exhaust the Free plan API budget.
    if not candidates:
        print('No new fresh verified source in this upstream run; zero Buffer requests, no post.')
        return
    api = Buffer()
    channel = api.target()
    proof = ROOT / 'docs/instagram/draft-check.json'
    check = json.loads(proof.read_text()) if proof.is_file() else {}
    if check.get('channel_id') != channel['id'] or check.get('status') != 'PRIVATE_DRAFT_VERIFIED':
        raise Block('Private image draft validation required before recurring publishing')
    for series, receipt, source in candidates:
        context = None
        if series == 'daily-rates':
            from market_context import fetch_context
            context = fetch_context()
        publish(ROOT, api, channel, series, receipt, source, datetime.now(SAST), context=context)


if __name__ == '__main__':
    try:
        main()
    except (Block, ReservationBlocked, _module.Block) as exc:
        print('::error::' + str(exc))
        raise SystemExit(1)
    except Exception:
        print('::error::Instagram operation failed; inspect the permanent reservation and Buffer before retrying')
        raise SystemExit(1)
