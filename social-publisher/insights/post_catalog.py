"""Post series names and verified publication receipts for social reporting."""
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit, parse_qs

POST_NAMES = {
    'daily_rates': 'Daily Prices',
    'weekly_gainers': 'Weekly Top Gainers',
    'why_swap': 'Why Swap',
}
FOLDERS = {'daily_rates': 'daily-rates', 'weekly_gainers': 'weekly-gainers', 'why_swap': 'why-swap'}
PAGE_ID = '1585634904622925'
LEGACY_PAGE_IDS = frozenset({"108130358772133"})
PAGE_IDS = frozenset({PAGE_ID}) | LEGACY_PAGE_IDS
SAST = ZoneInfo('Africa/Johannesburg')


class ReceiptError(ValueError):
    pass


def campaign_key(record):
    declared = record.get('campaign_key')
    if declared in POST_NAMES:
        return declared
    caption = record.get('caption', '')
    if isinstance(caption, str):
        if re.search(r'weekly\s+top\s+gainers', caption, re.I):
            return 'weekly_gainers'
        if re.search(r'why\s+swap', caption, re.I):
            return 'why_swap'
        # Instagram no longer carries a non-clickable mapped URL in its caption.
        # The approved medium educational format has a stable asset-specific heading.
        if (not re.search(r'https?://|www\.', caption, re.I)
                and re.search(r"here's what makes [^\n]{1,120} \(\$[A-Z0-9]+\) interesting:", caption, re.I)):
            return 'why_swap'
        # Educational social posts intentionally need not say 'Why Swap'.
        # Recognize the existing mapped campaign URL, not arbitrary URL text.
        for url in re.findall(r'https://[^\s<>]+', caption):
            try:
                p = urlsplit(url)
                q = parse_qs(p.query)
                if (p.netloc == 'www.coinoswap.com' and p.path == '/' and not p.fragment
                        and q.get('utm_source') in (['linkedin'], ['x'], ['facebook'], ['instagram'], ['telegram']) and q.get('utm_medium') == ['social']
                        and q.get('utm_campaign') == ['why_swap']
                        and len(q.get('to', [])) == 1 and len(q.get('utm_content', [])) == 1
                        and re.fullmatch(re.escape(q['to'][0]) + r'_\d{8}', q['utm_content'][0])):
                    return 'why_swap'
            except ValueError:
                continue
        if re.search(r'daily\s+(?:rates|prices)|crypto\s+price\s+check', caption, re.I):
            return 'daily_rates'
    return 'other'


def post_name(record):
    return POST_NAMES.get(campaign_key(record), 'Other')


def receipt_sources(daily_receipts):
    daily_receipts = Path(daily_receipts)
    sources = [('daily_rates', daily_receipts)]
    docs = daily_receipts.parent.parent
    if daily_receipts.parent.name == 'daily-rates' and docs.name == 'docs':
        sources.extend((key, docs / FOLDERS[key] / 'facebook-publications')
                       for key in ('weekly_gainers', 'why_swap'))
    return sources


def load_receipts(sources):
    results = {}
    for key, directory in sources:
        for path in sorted(Path(directory).glob('*.json')):
            if key == 'why_swap':
                if not re.fullmatch(r'\d{2}-[A-Z0-9]+', path.stem):
                    continue
            elif not re.fullmatch(r'20\d\d-\d\d-\d\d', path.stem):
                continue
            if path.is_symlink() or path.stat().st_size > 32_000:
                raise ReceiptError('invalid publication receipt file')
            try:
                item = json.loads(path.read_text(encoding='utf-8'))
                day = item['date_sast']
                if datetime.strptime(day, '%Y-%m-%d').date().isoformat() != day:
                    raise ValueError('date')
                stamp = datetime.fromisoformat(item['published_at_sast'])
                if stamp.tzinfo is None or stamp.astimezone(SAST).date().isoformat() != day:
                    raise ValueError('timestamp')
                page_id = item.get('page_id')
                provider_post_id = item.get('provider_post_id')
                if (item.get('status') != 'PUBLISHED'
                        or item.get('verification') != 'META_PAGE_PHOTO_READBACK'
                        or page_id not in PAGE_IDS
                        or item.get('platform', 'facebook' if key != 'daily_rates' else None) != 'facebook'
                        or item.get('campaign_key', key) != key
                        or not isinstance(provider_post_id, str)
                        or re.fullmatch(re.escape(page_id)+r'_[0-9]+', provider_post_id) is None):
                    raise ValueError('identity')
                if key == 'why_swap':
                    if item.get('coin_key') != path.stem:
                        raise ValueError('coin identity')
                elif path.stem != day:
                    raise ValueError('filename date')
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                raise ReceiptError('invalid verified Facebook receipt') from exc
            item = {**item, 'platform': 'facebook', 'campaign_key': key,
                    'source_receipt': f'docs/{FOLDERS[key]}/facebook-publications/{path.name}'}
            pid = item['provider_post_id']
            if pid in results and results[pid] != item:
                raise ReceiptError('conflicting duplicate publication receipt')
            results[pid] = item
    return list(results.values())
