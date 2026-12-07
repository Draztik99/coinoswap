"""Read-only Telegram receipt monitoring and public post view counters.

No bot token, user session, send request, browser script or private data access.
"""
import json
import re
from datetime import datetime
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from model import AnalyticsError, SAST, FIELDS, safe_url
from post_catalog import FOLDERS, POST_NAMES


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise AnalyticsError('Telegram counter redirect refused')


def load_telegram_receipts(docs):
    results = {}
    for key, folder in FOLDERS.items():
        for path in sorted((Path(docs) / folder / 'telegram-publications').glob('*.json')):
            if path.is_symlink() or path.stat().st_size > 64_000:
                raise AnalyticsError('invalid Telegram receipt file')
            item = json.loads(path.read_text())
            pid = item.get('provider_post_id')
            if isinstance(pid, bool) or not str(pid).isdigit() or int(pid) <= 0:
                raise AnalyticsError('invalid Telegram message ID')
            pid = str(pid)
            stamp = datetime.fromisoformat(item['published_at_sast'])
            if (item.get('platform') != 'telegram' or item.get('status') != 'PUBLISHED'
                    or item.get('verification') != 'TELEGRAM_SEND_RESPONSE'
                    or stamp.tzinfo is None or stamp.utcoffset() is None
                    or stamp.astimezone(SAST).date().isoformat() != item.get('date_sast')
                    or path.stem != item['date_sast']
                    or safe_url(item.get('public_url'), {'t.me'}) != 'https://t.me/coinoswap/' + pid):
                raise AnalyticsError('Telegram receipt identity mismatch')
            record = dict(item, provider_post_id=pid, campaign_key=key, post_name=POST_NAMES[key],
                          source_receipt=f'docs/{folder}/telegram-publications/{path.name}')
            if pid in results and results[pid] != record:
                raise AnalyticsError('conflicting Telegram publication receipts')
            results[pid] = record
    return list(results.values())


class Embed(HTMLParser):
    def __init__(self):
        super().__init__()
        self.identities = set()
        self.view_texts = []
        self.capture = False
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('data-post'):
            self.identities.add(attrs['data-post'])
        if 'tgme_widget_message_views' in attrs.get('class', '').split():
            self.capture = True
            self.view_texts.append('')
    def handle_endtag(self, tag):
        if tag == 'span':
            self.capture = False
    def handle_data(self, data):
        if self.capture:
            self.view_texts[-1] += data


def public_views(document, pid):
    parser = Embed()
    parser.feed(document)
    if parser.identities != {'coinoswap/' + str(pid)} or len(parser.view_texts) != 1:
        raise AnalyticsError('Telegram embed identity or view counter missing')
    raw = parser.view_texts[0].strip().replace('\u00a0', '').replace(',', '')
    match = re.fullmatch(r'(\d+(?:\.\d+)?)([KMB]?)', raw, re.I)
    if not match:
        raise AnalyticsError('unrecognized Telegram view counter')
    multiplier = {'': 1, 'K': 1000, 'M': 1000000, 'B': 1000000000}[match[2].upper()]
    number = Decimal(match[1]) * multiplier
    if number != number.to_integral_value() or number > 10**12:
        raise AnalyticsError('invalid Telegram view counter')
    return int(number), raw


def fetch_embed(pid):
    if not str(pid).isdigit():
        raise AnalyticsError('invalid Telegram embed ID')
    url = f'https://t.me/coinoswap/{pid}?embed=1&mode=tme'
    request = Request(url, headers={'User-Agent': 'CoinoSwap-ReadOnly-Analytics/1.0'})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        if response.status != 200:
            raise AnalyticsError('Telegram public counter unavailable')
        body = response.read(1_000_001)
    if len(body) > 1_000_000:
        raise AnalyticsError('Telegram embed exceeds safe size')
    return body.decode('utf-8')


def collect(*, docs=Path('docs'), output=Path('docs/social-analytics/snapshots/telegram'), now=None, fetch=fetch_embed, max_age_days=None):
    now = now or datetime.now(SAST)
    records = load_telegram_receipts(docs)
    if max_age_days is not None:
        from datetime import timedelta
        records = [r for r in records if now.date()-timedelta(days=max_age_days) <= datetime.fromisoformat(r['published_at_sast']).astimezone(SAST).date() <= now.date()]
    written, unavailable = 0, 0
    for receipt in records:
        pid = receipt['provider_post_id']
        try:
            views, raw = public_views(fetch(pid), pid)
        except Exception:
            unavailable += 1
            print('Telegram public views unavailable for verified message ' + pid)
            continue
        metrics = {field: None for field in FIELDS}
        metrics['views'] = views
        record = {name: receipt[name] for name in ('platform', 'provider_post_id', 'campaign_key', 'post_name',
            'date_sast', 'published_at_sast', 'public_url', 'source_receipt')}
        record.update(schema_version=1, collected_at_sast=now.astimezone(SAST).isoformat(timespec='seconds'),
            source='Telegram public post embed (read-only)', metric_status='partial', metrics=metrics,
            raw_views=raw, metric_note='Approximate view counter; includes forwarded and repeat views. Not unique reach.')
        folder = Path(output) / pid
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (now.astimezone(SAST).strftime('%Y-%m-%dT%H%M%S') + '.json')
        if not path.exists():
            with path.open('x') as handle:
                json.dump(record, handle, indent=2, ensure_ascii=False)
            written += 1
    return dict(status='PARTIAL' if unavailable else 'COLLECTED', verified_posts=len(records),
                snapshots_created=written, unavailable_posts=unavailable)


class ChannelPreview(HTMLParser):
    """Read the public channel's subscriber count, not individual member data."""
    def __init__(self):
        super().__init__()
        self.capture=False
        self.counts=[]
    def handle_starttag(self,tag,attrs):
        if tag=="div" and "tgme_page_extra" in dict(attrs).get("class","").split():
            self.capture=True
            self.counts.append("")
    def handle_endtag(self,tag):
        if tag=="div":
            self.capture=False
    def handle_data(self,data):
        if self.capture:
            self.counts[-1]+=data


def public_subscribers(document):
    parser=ChannelPreview()
    parser.feed(document)
    if len(parser.counts)!=1:
        raise AnalyticsError("Telegram subscriber counter missing or ambiguous")
    raw=" ".join(parser.counts[0].split())
    match=re.fullmatch(r"([0-9]+(?:[ ,][0-9]{3})*) subscribers?",raw,re.I)
    if not match:
        raise AnalyticsError("Telegram exact subscriber count unavailable")
    value=int(match[1].replace(" ","").replace(",",""))
    if not 0<=value<=10**12:
        raise AnalyticsError("Telegram subscriber count out of range")
    return value


def fetch_channel():
    url="https://t.me/coinoswap"
    request=Request(url,headers={"User-Agent":"CoinoSwap-ReadOnly-Analytics/1.0"})
    with build_opener(NoRedirect()).open(request,timeout=12) as response:
        if response.status!=200 or response.geturl()!=url:
            raise AnalyticsError("Telegram channel preview unavailable")
        body=response.read(1_000_001)
    if len(body)>1_000_000:
        raise AnalyticsError("Telegram channel preview too large")
    return body.decode("utf-8")


def channel_observation(now,fetch=fetch_channel):
    value=public_subscribers(fetch())
    return {"subscribers":value,"at":now.astimezone(SAST).isoformat(timespec="seconds"),
            "source":"Telegram public channel preview"}

if __name__ == '__main__':
    result = collect()
    print(json.dumps(result))
    if result['unavailable_posts']:
        raise SystemExit(1)
