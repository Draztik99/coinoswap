"""Prepare fresh weekly gainers and deliver one verified Facebook Page photo."""
import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import ssl
import sys
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener
from zoneinfo import ZoneInfo

import requests
from PIL import Image, ImageChops, ImageDraw, ImageFont

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'social-publisher'))
sys.path.insert(0, str(REPO / 'social-publisher/live'))
from contracts import facebook_page_photo
from cta import select_cta, adapt_caption
from campaign_urls import retag
from facebook_health import GRAPH_ME_URL, _RejectRedirects, _safe_token
from facebook_page_auth import COINOSWAP_PAGE_ID, confirm_page_token_identity
from facebook_once import _get_json, MAX_BYTES, PAGE_POST_ENDPOINT, published_posts_date_scoped_url
from receipts import facebook_verify_spec, verify_facebook_photo
from tag_ledger import TagReservation
from schedule_policy import holiday, recovery_cutoff

SAST = ZoneInfo('Africa/Johannesburg')
ROOT = REPO / 'docs/weekly-gainers'
TEMPLATE = REPO / 'weekly-gainers/assets/coinoswap_weekly_top_gainers_template.png'
CAPTION = REPO / 'weekly-gainers/master_tweet_format.txt'


class Block(RuntimeError):
    pass


def target_for(now):
    return now.replace(hour=15, minute=0, second=0, microsecond=0)


def caption(coins, day=None, platform="facebook", *, format_version=5):
    # Preserve the approved headline, ranking rows and hashtags; rotate only the CTA.
    master = CAPTION.read_text(encoding='utf-8').strip().split('\n\n')
    if len(master) != 3:
        raise Block('master caption must contain heading, five rows and footer')
    rows = '\n'.join(f"{c['name']} ${c['symbol'].lstrip('$')} +{c['gain']:.1f}%" for c in coins)
    text = master[0] + '\n\n' + rows + '\n\n' + master[2]
    if day is None:
        return text
    result = adapt_caption(text, day, platform, 'weekly-gainers')
    if format_version >= 5 or (platform == "facebook" and format_version >= 3):
        result = result.replace("\n👉 https://www.coinoswap.com/\n", "\n\n👉 https://www.coinoswap.com/\n\n")
    if format_version >= 5 and platform in ('facebook','instagram','telegram'):
        from campaign_hashtags import apply_hashtags
        result = apply_hashtags(result, 'weekly-gainers', ranked_assets=tuple(c['symbol'] for c in coins), platform=platform, day=day)
    return retag(result,platform,'weekly-gainers',day) if format_version>=4 else result


def select_coins(payload, now):
    if int(payload.get('status', {}).get('error_code', -1)) != 0:
        raise Block('market data API returned an error')
    records = payload.get('data')
    if not isinstance(records, list):
        raise Block('ranked market listing missing')
    eligible = []
    ranks = set()
    ids = set()
    for row in records:
        rank = row.get('cmc_rank')
        if type(rank) is not int or not 1 <= rank <= 300:
            continue
        if rank in ranks or row.get('id') in ids:
            raise Block('duplicate market rank or coin ID')
        ranks.add(rank)
        ids.add(row.get('id'))
        quotes = row.get('quote')
        usd = quotes.get('USD') if isinstance(quotes, dict) else next(
            (q for q in quotes if q.get('symbol') == 'USD' or q.get('id') == 2781), None
        ) if isinstance(quotes, list) else None
        if not isinstance(usd, dict):
            raise Block('USD quote missing')
        stamp = datetime.fromisoformat(usd['last_updated'].replace('Z', '+00:00'))
        if stamp.tzinfo is None or (now - stamp).total_seconds() < -60:
            raise Block('stale ranked market snapshot')
        change = usd.get('percent_change_7d')
        if change is None:  # New listings without seven-day history are ineligible.
            continue
        gain = float(change)
        if not math.isfinite(gain):
            raise Block('invalid seven-day percentage')
        if gain <= 0:
            continue
        name, symbol, asset_id = row.get('name'), row.get('symbol'), row.get('id')
        if (not isinstance(name, str) or not name.strip() or len(name) > 120
                or not isinstance(symbol, str) or not symbol.isprintable() or not 1 <= len(symbol) <= 40
                or not ((type(asset_id) is int and asset_id > 0) or
                        (isinstance(asset_id, str) and re.fullmatch(r'[a-z0-9-]+', asset_id)))):
            raise Block('invalid coin identity')
        eligible.append(dict(id=asset_id, name=name, symbol=symbol, gain=gain, logo_url=row.get('image'),
                             market_cap_rank=rank, quote_updated_at=stamp.isoformat()))
    if ranks != set(range(1, 301)):
        raise Block('incomplete top-300 market-cap listing')
    winners = sorted(eligible, key=lambda c: (-c['gain'], c['market_cap_rank']))[:5]
    if len(winners) != 5:
        raise Block('fewer than five positive seven-day gainers')
    if any((now-datetime.fromisoformat(c['quote_updated_at'])).total_seconds() > 900 for c in winners):
        raise Block('selected gainer quote is stale')
    return winners


def font(size, bold=True):
    filename = 'Lato-Bold.ttf' if bold else 'Lato-Regular.ttf'
    directory = Path(os.environ.get('COINOSWAP_FONT_DIR', '/usr/share/fonts/truetype/lato'))
    return ImageFont.truetype(str(directory / filename), size)


def fitted(draw, text, width, size, bold=True):
    while size > 14:
        face = font(size, bold)
        if draw.textlength(text, font=face) <= width:
            return face
        size -= 1
    raise Block('coin label exceeds available width')


def render(coins, now, logos):
    # Scale the saved spacious design to the standard CoinoSwap social size.
    canvas = Image.open(TEMPLATE).convert('RGB').resize((1920, 1080), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(canvas)
    draw.text((116, 250), now.strftime('%b %d, %Y').upper().replace(' 0', ' '),
              font=font(30), fill='white')
    for index, coin in enumerate(coins):
        y = 210 + index * 140
        icon = logos[coin['id']].convert('RGBA')
        icon.thumbnail((78, 78), Image.Resampling.LANCZOS)
        mask = Image.new('L', icon.size, 0)
        ImageDraw.Draw(mask).ellipse((0, 0, icon.width-1, icon.height-1), fill=255)
        mask = ImageChops.multiply(mask, icon.getchannel('A'))
        canvas.paste(icon, (930 + (78-icon.width)//2, y-39 + (78-icon.height)//2), mask)
        gain = f"+{coin['gain']:.1f}%"
        gain_font = fitted(draw, gain, 280, 58)
        draw.text((1825, y), gain, font=gain_font, fill='#FFA400', anchor='rm')
        name_font = fitted(draw, coin['name'], 475, 49)
        draw.text((1070, y-23), coin['name'], font=name_font, fill='white', anchor='lm')
        draw.text((1070, y+29), coin['symbol'], font=fitted(draw, coin['symbol'], 475, 31, False),
                  fill='#BDBDBD', anchor='lm')
    out = io.BytesIO()
    canvas.save(out, format='PNG')
    return out.getvalue()


def scheduled_window(now, *, preparation=False):
    target=target_for(now)
    start=target-timedelta(minutes=25) if preparation else target
    return not holiday(now) and now.weekday()==4 and start<=now<=recovery_cutoff(now)

def retry_read(operation, *, wait=None, label='market data'):
    """Bounded retries of reads only; never retry social publication mutations."""
    wait = wait or time.sleep
    for attempt in range(3):
        try:
            return operation()
        except (requests.RequestException, Block, ValueError, TypeError, KeyError, OSError, AttributeError) as exc:
            response = getattr(exc, 'response', None)
            status = getattr(response, 'status_code', None)
            if isinstance(status, int) and 400 <= status < 500 and status != 429:
                raise Block(label + ' rejected (HTTP ' + str(status) + ')') from None
            delay = (3, 8, 0)[attempt]
            if status == 429:
                try:
                    retry_after = int(response.headers.get('Retry-After', '20'))
                except (TypeError, ValueError):
                    retry_after = 20
                if retry_after > 30:
                    raise Block(label + ' rate limited; defer to next scheduled trigger') from None
                delay = max(20, retry_after)
            if attempt == 2:
                reason = str(exc) if isinstance(exc, Block) else type(exc).__name__
                raise Block(label + ' unavailable after 3 bounded attempts: ' + reason) from None
            wait(delay)


def ranked_snapshot(*, get=None, now=None, wait=None):
    """Read overlapping pages; select by explicit rank, not page offsets.

    CoinGecko is a moving listing. Independent pages can repeat coins at the
    boundary. Cover the first 250 ranks with page 1 and obtain ranks 251–300
    from a second page that deliberately overlaps (nominally ranks 201–400).
    Exact duplicates are harmless; conflicting ranks/IDs or gaps still fail
    the strict selection contract. Re-fetch BOTH pages if the snapshot fails.
    """
    get = get or requests.get
    now = now or (lambda: datetime.now(SAST))
    def read():
        records = []
        seen = {}
        for page, size, low, high in ((1, 250, 1, 250), (2, 200, 251, 300)):
            response = get('https://api.coingecko.com/api/v3/coins/markets',
                params={'vs_currency':'usd','order':'market_cap_desc',
                        'per_page':size,'page':page,'price_change_percentage':'7d'}, timeout=25)
            response.raise_for_status()
            rows = response.json()
            if not isinstance(rows, list):
                raise Block('CoinGecko market listing missing')
            for row in rows:
                if not isinstance(row, dict):
                    raise Block('invalid market record')
                rank = row.get('market_cap_rank')
                if type(rank) is not int or not low <= rank <= high:
                    continue
                key = (rank, row['id'])
                if key in seen:
                    if seen[key] == row:
                        continue
                    raise Block('conflicting duplicate market record')
                seen[key] = row
                records.append(dict(id=row['id'], name=row['name'],
                    symbol=row['symbol'].upper(), image=row['image'], cmc_rank=rank,
                    quote={'USD':dict(last_updated=row['last_updated'],
                        percent_change_7d=row.get('price_change_percentage_7d_in_currency'))}))
        return select_coins({'status':{'error_code':0},'data':records}, now())
    return retry_read(read, wait=wait, label='weekly market snapshot')


def provider_logo(coin, *, get=None, wait=None):
    from urllib.parse import urlsplit
    get = get or requests.get
    location = urlsplit(coin['logo_url'])
    if location.scheme != 'https' or location.hostname not in {'coin-images.coingecko.com', 'assets.coingecko.com'}:
        raise Block('unrecognized provider logo host')
    def read():
        response = get(coin['logo_url'], timeout=15)
        response.raise_for_status()
        if len(response.content) > 1_000_000:
            raise Block('coin logo response too large')
        with Image.open(io.BytesIO(response.content)) as icon:
            return icon.convert('RGBA')
    return retry_read(read, wait=wait, label='official coin logo')


def prepare(now):
    if holiday(now): raise Block('holiday blackout')
    coins = ranked_snapshot()
    logos = {coin['id']: provider_logo(coin) for coin in coins}
    png = render(coins, now, logos)
    data = dict(status='VALIDATED', date_sast=now.date().isoformat(),
        target_sast=target_for(now).isoformat(), prepared_at_sast=datetime.now(SAST).isoformat(),
        source='CoinGecko', universe='market_cap_rank_1_to_300', period='7d', coins=coins,
        caption=caption(coins, now.date()), caption_format_version=5, cta_text=select_cta(now.date(), "facebook", "weekly-gainers"), image_sha256=hashlib.sha256(png).hexdigest(),
        template_sha256=hashlib.sha256(TEMPLATE.read_bytes()).hexdigest())
    ROOT.mkdir(parents=True, exist_ok=True)
    base = ROOT / data['date_sast']
    base.with_suffix('.png').write_bytes(png)
    base.with_suffix('.json').write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n')
    return data


def publish(now, sha, manual=False):
    env = os.environ
    if (env.get('GITHUB_REF') != 'refs/heads/main'
            or env.get('GITHUB_REPOSITORY') != 'Draztik99/coinoswap'
            or env.get('WEEKLY_GAINERS_APPROVAL') != 'I_APPROVE_COINOSWAP_WEEKLY_GAINERS_FB'
            or env.get('COINOSWAP_METRICOOL_FB_DISABLED') != 'confirmed'
            or not re.fullmatch(r'[0-9a-f]{40}', sha)):
        raise Block('weekly publishing environment unavailable')
    token = env.get('COINOSWAP_FB_PAGE_ACCESS_TOKEN')
    if not _safe_token(token):
        raise Block('Page token unavailable')
    day = now.date().isoformat()
    base = ROOT / day
    data = json.loads(base.with_suffix('.json').read_text())
    png = base.with_suffix('.png').read_bytes()
    if (data['date_sast'] != day or data['status'] != 'VALIDATED'
            or data['caption'] != caption(data['coins'], data['date_sast'] if data.get('caption_format_version', 1)>=2 else None, format_version=data.get('caption_format_version', 1))
            or hashlib.sha256(png).hexdigest() != data['image_sha256']):
        raise Block('weekly source image or caption mismatch')
    target = target_for(now)
    def in_window():
        current = datetime.now(SAST)
        age = (current-datetime.fromisoformat(data['prepared_at_sast'])).total_seconds()
        return (not holiday(current) and current.date().isoformat() == day and 0 <= age <= 900
                and all(-60 <= (current-datetime.fromisoformat(c['quote_updated_at'])).total_seconds() <= 900
                        for c in data['coins'])
                and (manual or scheduled_window(current)))
    if not in_window():
        raise Block('outside Friday 15:00 SAST publication window or stale data')
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context()), _RejectRedirects())
    confirm_page_token_identity(_get_json(opener, GRAPH_ME_URL, token, allowed={GRAPH_ME_URL}))
    feed_url = published_posts_date_scoped_url(day)
    feed = _get_json(opener, feed_url, token, allowed={feed_url})
    if not isinstance(feed.get('data'), list) or (feed.get('paging') or {}).get('next'):
        raise Block('incomplete Facebook readback')
    if any(re.search(r'weekly\s+top\s+gainers', str(post.get('message', '')), re.I) for post in feed['data']):
        raise Block('weekly gainers already present on Facebook today')
    url = f'https://raw.githubusercontent.com/Draztik99/coinoswap/{sha}/docs/weekly-gainers/{day}.png'
    public = requests.get(url, timeout=15)
    public.raise_for_status()
    if public.content != png:
        raise Block('public pinned source mismatch')
    if not in_window():
        raise Block('publishing window elapsed')
    tag = 'coinoswap-facebook-weekly-gainers-' + day
    TagReservation(REPO)._reserve_tag(tag, request_id=None)
    if not in_window():
        raise Block('window elapsed after reservation, no send attempted')
    spec = facebook_page_photo(COINOSWAP_PAGE_ID, data['caption'], url)
    request = Request(PAGE_POST_ENDPOINT, method='POST', data=urlencode(dict(
        url=spec.body['url'], caption=spec.body['caption'], published='true')).encode(),
        headers={'Authorization': 'Bearer '+token, 'Content-Type': 'application/x-www-form-urlencoded'})
    # One send only. A network ambiguity retains the durable reservation.
    try:
        with opener.open(request, timeout=20) as response:
            posted = json.loads(response.read(MAX_BYTES))
        photo_id = posted['id']
        verify = facebook_verify_spec(photo_id)
        verify_url = verify.url + '?' + urlencode(verify.body)
        verified = verify_facebook_photo(photo_id, _get_json(opener, verify_url, token, allowed={verify_url}))
    except Exception:
        raise Block('UNKNOWN delivery, reservation retained. Inspect Meta before any further send.') from None
    receipt = dict(status='PUBLISHED', verification='META_PAGE_PHOTO_READBACK',
        page_id=COINOSWAP_PAGE_ID, provider_post_id=verified.provider_post_id,
        public_url=verified.public_url, source_commit=sha, source_image_sha256=data['image_sha256'],
        date_sast=day, published_at_sast=datetime.now(SAST).isoformat(), reservation=tag,
        github_run_id=env.get('GITHUB_RUN_ID'))
    folder = ROOT / 'facebook-publications'
    folder.mkdir(exist_ok=True)
    with (folder / (day+'.json')).open('x') as handle:
        json.dump(receipt, handle, indent=2)
    print(json.dumps(receipt))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['gate', 'prepare', 'publish'])
    parser.add_argument('--manual', action='store_true')
    parser.add_argument('--commit-sha', default='')
    args = parser.parse_args()
    now = datetime.now(SAST)
    target = target_for(now)
    if holiday(now):
        if args.mode == 'gate':
            with open(os.environ['GITHUB_OUTPUT'],'a') as handle: handle.write('selected=false\n')
        print('Holiday blackout; no Weekly Top Gainers publication')
        return
    if args.mode == 'gate':
        selected = args.manual or scheduled_window(now,preparation=True)
        if (ROOT/'facebook-publications'/(now.date().isoformat()+'.json')).exists():
            with open(os.environ['GITHUB_OUTPUT'],'a') as handle: handle.write('selected=false\n')
            return
        tag = 'coinoswap-facebook-weekly-gainers-' + now.date().isoformat()
        import subprocess
        lookup = subprocess.run(['git','ls-remote','--exit-code','--refs','origin','refs/tags/'+tag],
                                capture_output=True, timeout=20)
        if lookup.returncode not in (0, 2):
            raise Block('could not check publication reservation')
        if lookup.returncode == 0:
            if not (ROOT/'facebook-publications'/(now.date().isoformat()+'.json')).exists():
                raise Block('reserved delivery needs readback reconciliation before further sends')
            selected = False
        with open(os.environ['GITHUB_OUTPUT'], 'a') as handle:
            handle.write('selected='+str(selected).lower()+'\n')
        return
    if args.mode == 'prepare':
        if not args.manual:
            if not scheduled_window(now,preparation=True):
                raise Block('outside Friday preparation window')
            while datetime.now(SAST) < target-timedelta(minutes=4):
                time.sleep(max(0, min(30, (target-timedelta(minutes=4)-datetime.now(SAST)).total_seconds())))
        prepare(datetime.now(SAST))
        return
    if not args.manual:
        while datetime.now(SAST) < target:
            time.sleep(max(0, min(30, (target-datetime.now(SAST)).total_seconds())))
    publish(datetime.now(SAST), args.commit_sha, args.manual)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Upstream errors can include credentials in request details.
        print('WEEKLY_GAINERS_FAILED: '+(str(exc) if isinstance(exc, Block) else type(exc).__name__), file=sys.stderr)
        sys.exit(2)
