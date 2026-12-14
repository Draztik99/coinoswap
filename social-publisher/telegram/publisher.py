"""Mirror newly verified CoinoSwap publications to Telegram, once per series/day.

No feed scraping, history replay, token output, paid broadcast or automatic POST retry.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'live'))
sys.path.insert(0, str(ROOT))
from cta import adapt_caption
from tag_ledger import TagReservation, ReservationBlocked

SAST = ZoneInfo('Africa/Johannesburg')
FOOTER_LINKS = (
    ('💱 Exchange', 'https://www.coinoswap.com/'),
    ('𝕏  X (Twitter)', 'https://x.com/CoinoSwap'),
    ('🔴 YouTube', 'https://www.youtube.com/@coinoswap'),
    ('⚪ Medium', 'https://medium.com/@CoinoSwap'),
)
FOOTER = ' | '.join(f'<a href="{url}"><b>{label}</b></a>' for label, url in FOOTER_LINKS)
SERIES = {'daily-rates': 'Daily Prices', 'why-swap': 'Why Swap', 'weekly-gainers': 'Weekly Top Gainers'}


class Block(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise Block('Telegram redirect refused')


def _safe_telegram_detail(value, token_base):
    text = str(value or '').replace(token_base, '[redacted]')
    text = re.sub(r'\b[0-9]{5,}:[A-Za-z0-9_-]{20,}\b', '[redacted]', text)
    text = re.sub(r'https?://\S+', '[url]', text)
    return re.sub(r'\s+', ' ', text).strip()[:180]


class Telegram:
    def __init__(self, token):
        if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+', token or ''):
            raise Block('Telegram bot token is missing or malformed')
        self.base = 'https://api.telegram.org/bot' + token + '/'
        self.opener = build_opener(NoRedirect())

    def call(self, method, fields, *, image=None):
        if method not in ('getMe', 'getChat', 'getChatMember', 'sendPhoto'):
            raise Block('unsupported Telegram method')
        if image is None:
            data = json.dumps(fields).encode()
            content_type = 'application/json'
        else:
            boundary = 'CoinoSwap' + os.urandom(16).hex()
            parts = []
            for name, value in fields.items():
                parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="coinoswap.png"\r\nContent-Type: image/png\r\n\r\n'.encode() + image + b'\r\n')
            parts.append(f'--{boundary}--\r\n'.encode())
            data = b''.join(parts)
            content_type = 'multipart/form-data; boundary=' + boundary
        try:
            with self.opener.open(Request(self.base + method, data=data, headers={'Content-Type': content_type}), timeout=40) as response:
                result = json.load(response)
        except HTTPError as exc:
            detail = ''
            try:
                payload = json.loads(exc.read(65536).decode('utf-8', 'replace'))
                detail = str(payload.get('description') or '')
            except Exception:
                pass
            detail = _safe_telegram_detail(detail, self.base)
            suffix = ': ' + detail if detail else ''
            raise Block(f'Telegram HTTP {exc.code}{suffix}; reservation retained') from None
        except URLError as exc:
            detail = _safe_telegram_detail(str(exc.reason), self.base)
            reason = detail or type(exc.reason).__name__
            raise Block(f'Telegram transport error ({reason}); reservation retained') from None
        except TimeoutError:
            raise Block('Telegram request timed out; reservation retained') from None
        except Exception as exc:
            raise Block(f'Telegram request failed ({type(exc).__name__}); reservation retained') from None
        if result.get('ok') is not True:
            detail = _safe_telegram_detail(str(result.get('description') or ''), self.base)
            code = result.get('error_code')
            suffix = f' (error {code})' if code is not None else ''
            if detail:
                suffix += ': ' + detail
            raise Block('Telegram API rejected request' + suffix + '; reservation retained')
        return result['result']


def preflight(api, destination):
    me = api.call('getMe', {})
    if me.get('is_bot') is not True or me.get('username', '').lower() != 'coinoswapsocialbot':
        raise Block('token does not identify @coinoswapsocialbot')
    chat = api.call('getChat', {'chat_id': destination})
    if chat.get('type') != 'channel' or chat.get('title') != 'CoinoSwap | Exchange News':
        raise Block('Channel identity mismatch: ' + json.dumps({'type': chat.get('type'), 'title': chat.get('title')}, ensure_ascii=True))
    member = api.call('getChatMember', {'chat_id': chat['id'], 'user_id': me['id']})
    if member.get('status') != 'administrator' or member.get('can_post_messages') is not True:
        raise Block('bot requires channel administrator Post Messages permission')
    return chat


from campaign_hashtags import ASSET_TOPICS, campaign_hashtags as telegram_hashtags, apply_hashtags

def make_caption(text, *, series=None, ticker=None, ranked_assets=(), day=None):
    if not isinstance(text, str) or not text.strip():
        raise Block('source caption is missing')
    if series is not None:
        text = apply_hashtags(text, series, ticker=ticker, ranked_assets=ranked_assets, platform='telegram', day=day)
    # Preserve the actual tracked destination, using Telegram's native HTML link.
    urls=re.findall(r'https://(?:www\.)?coinoswap\.com/\?[^\s<>]+|https://coinoswap-link-tracker\.[a-z0-9-]+\.workers\.dev/r/(?:telegram)/(?:daily-rates|weekly-gainers|why-swap)/\d{4}-\d{2}-\d{2}(?:/[a-z0-9]{1,12})?',text)
    target=urls[0] if urls else None
    footer=FOOTER.replace('https://www.coinoswap.com/',html.escape(target,quote=True),1) if target else FOOTER
    visible_text=text.strip()
    caption=html.escape(visible_text)
    if target and series is not None:
        label='Swap for '+str(ticker).upper() if series=='why-swap' else 'https://coinoswap.com'
        # Replace only the exact campaign URL, never arbitrary external links.
        caption=caption.replace(html.escape(target), '<a href="'+html.escape(target,quote=True)+'">'+html.escape(label)+'</a>')
        visible_text=visible_text.replace(target,label)
    caption=caption.replace('Fear &amp; Greed:', '<a href="https://alternative.me/crypto/fear-and-greed-index/">Fear &amp; Greed</a>:') + '\n\n' + footer
    # Match the user's manual layout: bold labels and percentage figures.
    caption = re.sub(r'(?m)^(• )((?:Daily move|Short-term trend|Weekly picture|Bitcoin|Ethereum|Monero|Against Bitcoin|Against Ethereum|Against Monero):)',
                     r'\1<b>\2</b>', caption)
    caption = re.sub(r'(?<![A-Za-z0-9])([+−-]?\d+(?:\.\d+)?%)', r'<b>\1</b>', caption)
    visible = visible_text + '\n\n' + ' | '.join(label for label, _ in FOOTER_LINKS)
    if len(visible.encode('utf-16-le')) // 2 > 1024:
        raise Block('caption including footer exceeds Telegram photo limit; source needs shortening')
    return caption


def timestamp(value):
    try:
        result = datetime.fromisoformat(value)
        if result.utcoffset() is None:
            raise ValueError()
        return result
    except (ValueError, TypeError):
        raise Block('invalid publication timestamp') from None


def source_for(repo, series, receipt, now, upstream_run, *, caption_formatter=make_caption):
    if receipt.get('status') != 'PUBLISHED' or receipt.get('verification') != 'META_PAGE_PHOTO_READBACK':
        raise Block('verified Facebook receipt required')
    if str(receipt.get('github_run_id')) != str(upstream_run):
        return None
    sent = timestamp(receipt.get('published_at_sast'))
    if receipt.get('date_sast') != now.date().isoformat() or not timedelta(0) <= now - sent <= timedelta(minutes=10):
        return None  # No history replay or stale price delivery after delayed runners.
    sha = receipt.get('source_commit', '')
    if not re.fullmatch('[0-9a-f]{40}', sha):
        raise Block('immutable source commit required')
    day = receipt['date_sast']
    if series == 'why-swap':
        key = receipt.get('coin_key', '')
        if not re.fullmatch(r'[0-9]{2}-[A-Z]+', key):
            raise Block('invalid Why Swap coin key')
        source_path = f'docs/why-swap/assets/{day}-{key}.json'
    else:
        source_path = f'docs/{series}/{day}.json'
    def at_commit(path):
        try:
            return subprocess.check_output(['git', 'show', f'{sha}:{path}'], cwd=repo, stderr=subprocess.DEVNULL, timeout=20)
        except Exception:
            raise Block('immutable source unavailable') from None
    audit = json.loads(at_commit(source_path))
    if audit.get('status') != 'VALIDATED' or audit.get('date_sast') != day:
        raise Block('validated same-day source required')
    image_path = str(Path(source_path).with_suffix('.png'))
    image = at_commit(image_path)
    digest = hashlib.sha256(image).hexdigest()
    source_digest = audit.get('image', {}).get('sha256') or audit.get('image_sha256')
    if digest != source_digest or digest != receipt.get('source_image_sha256'):
        raise Block('image checksum does not match source and receipt')
    if not image.startswith(b'\x89PNG\r\n\x1a\n') or len(image) > 10_000_000:
        raise Block('source must be a Telegram-compatible PNG below 10 MB')
    if series == 'daily-rates':
        for coin in ('BTC', 'ETH', 'XMR'):
            quote = audit['coins'][coin]['coinmarketcap']['updated_sast']
            if not timedelta(0) <= now - timestamp(quote) <= timedelta(minutes=5):
                raise Block('Daily Prices are now older than five minutes; no Telegram send')
    return audit, image, caption_formatter(audit['caption'])


def publish(repo, api, chat, series, receipt, source, now, *, existing_reservation=False):
    from schedule_policy import holiday, repeat_allowed
    if holiday(now): raise Block('holiday blackout')
    if series=='why-swap' and not repeat_allowed(Path(repo)/'docs/why-swap',source[0]['coin_key'],now.date()): raise Block('Why Swap repeat cooldown')
    audit, image, caption = source
    day = receipt['date_sast']
    folder = repo / f'docs/{series}/telegram-publications'
    output = folder / (day + '.json')
    if output.exists():
        print(f'{SERIES[series]}: already recorded; skipped')
        return
    tag = f'coinoswap-telegram-{series}-{day}'
    exists = subprocess.run(['git', 'ls-remote', '--exit-code', '--refs', 'origin', 'refs/tags/' + tag], cwd=repo, capture_output=True, timeout=20)
    if exists.returncode == 0:
        if not existing_reservation:
            print(f'{SERIES[series]}: already reserved; skipped (no second send)')
            return
        recovery_tag = tag + '-recovery-1'
        recovery = subprocess.run(['git', 'ls-remote', '--exit-code', '--refs', 'origin', 'refs/tags/' + recovery_tag], cwd=repo, capture_output=True, timeout=20)
        if recovery.returncode == 0:
            raise Block('controlled recovery was already reserved; reconcile before any further send')
        if recovery.returncode != 2:
            raise Block('recovery reservation lookup unavailable; no send attempted')
        TagReservation(repo)._reserve_tag(recovery_tag, request_id=None)
        active_reservation = recovery_tag
    elif exists.returncode == 2:
        TagReservation(repo)._reserve_tag(tag, request_id=None)
        active_reservation = tag
    else:
        raise Block('reservation lookup unavailable; no send attempted')
    # Durable reservation is pushed BEFORE the only send. Unknown outcome blocks retries.
    result = api.call('sendPhoto', {'chat_id': chat['id'], 'caption': caption, 'parse_mode': 'HTML'}, image=image)
    if (result.get('chat', {}).get('id') != chat['id'] or not result.get('message_id') or not result.get('photo')):
        raise Block('unexpected send response; reservation retained, never resend automatically')
    folder.mkdir(parents=True, exist_ok=True)
    record = dict(status='PUBLISHED', platform='telegram', post_name=SERIES[series], date_sast=day,
        provider_post_id=result['message_id'], source_commit=receipt['source_commit'],
        source_image_sha256=receipt['source_image_sha256'], reservation_tag=active_reservation,
        published_at_sast=datetime.fromtimestamp(result['date'], SAST).isoformat(),
        github_run_id=os.getenv('GITHUB_RUN_ID'), upstream_run_id=receipt['github_run_id'],
        verification='TELEGRAM_SEND_RESPONSE', footer_links=[url for _, url in FOOTER_LINKS])
    if receipt.get('mode') == 'INDEPENDENT_TELEGRAM':
        record['mode'] = 'INDEPENDENT_TELEGRAM'
        record['source_audit_path'] = receipt['source_audit_path']
        record['upstream_run_id'] = None
    if audit.get('coin_key'):
        record['coin_key'] = audit['coin_key']
    record['telegram_caption_html'] = caption
    record['hashtags'] = re.findall(r'(?<!\S)#[A-Za-z0-9_]+', caption)
    if audit.get('telegram_market_context'):
        record['market_context'] = audit['telegram_market_context']
    if chat.get('username'):
        record['public_url'] = f"https://t.me/{chat['username']}/{result['message_id']}"
    with output.open('x') as handle:
        json.dump(record, handle, indent=2)
    print(f'{SERIES[series]}: Telegram confirmed publication')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--upstream-run', default='')
    args = parser.parse_args()
    api = Telegram(os.getenv('COINOSWAP_TELEGRAM_BOT_TOKEN'))
    destination = os.getenv('COINOSWAP_TELEGRAM_CHAT_ID', '')
    if not re.fullmatch(r'@[A-Za-z0-9_]+|-[0-9]+', destination):
        raise Block('channel secret must be @username or negative numeric channel ID')
    chat = preflight(api, destination)
    print('Verified @coinoswapsocialbot and CoinoSwap news channel Post Messages permission')
    if args.preflight:
        print('Read-only connection check complete. No message sent.')
        return
    raise Block('Facebook-triggered Telegram publishing retired; use independent scheduled workflows')


if __name__ == '__main__':
    try:
        main()
    except (Block, ReservationBlocked) as exc:
        print(f'::error::{exc}', file=sys.stderr)
        sys.exit(1)
    except Exception:
        print('::error::Telegram processing failed. Inspect reservation and channel before any retry.', file=sys.stderr)
        sys.exit(1)
