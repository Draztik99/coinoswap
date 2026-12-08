"""Independent, fresh, once-per-day Telegram Daily Prices delivery."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timedelta

from publisher import Telegram, preflight, publish, make_caption, SAST, Block
from market_context import fetch_context, market_caption
from prepare_rates import COINS, kraken, checked, render, OUTPUT_SIZE
from posting_slots import slot_for_date, holiday

REPO = Path(__file__).resolve().parents[2]
BASE = REPO / 'docs/daily-rates'

def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO, stderr=subprocess.DEVNULL, timeout=25, text=True).strip()

def eligible(now):
    if holiday(now): return False
    h, m = slot_for_date(now.date())
    target = now.replace(hour=h, minute=m, second=0, microsecond=0)
    return target <= now <= now.replace(hour=17, minute=30, second=0, microsecond=0)

def missing(day):
    if (BASE / 'telegram-publications' / (day + '.json')).exists():
        print('Telegram receipt exists; no duplicate')
        return False
    tag = 'coinoswap-telegram-daily-rates-' + day
    result = subprocess.run(['git', 'ls-remote', '--exit-code', '--refs', 'origin', 'refs/tags/' + tag],
                            cwd=REPO, capture_output=True, timeout=20)
    if result.returncode == 0:
        raise Block('Telegram reservation already exists without local receipt; reconcile before any resend')
    if result.returncode != 2:
        raise Block('Reservation lookup unavailable')
    return True

def main():
    now = datetime.now(SAST)
    day = now.date().isoformat()
    if not eligible(now) or not missing(day):
        return
    api = Telegram(os.environ.get('COINOSWAP_TELEGRAM_BOT_TOKEN'))
    chat = preflight(api, '@coinoswap')
    context = fetch_context()
    secondary = kraken()
    prices, audit_coins = {}, {}
    for sym, (_, _, limit) in COINS.items():
        a, b = context['coins'][sym], secondary[sym]
        delta = 100 * abs(a['usd'] - b['usd']) / a['usd']
        if delta > limit:
            raise Block(sym + ' source deviation exceeds limit')
        prices[sym] = a['usd']
        audit_coins[sym] = dict(display_usd=round(a['usd'], 2), coinmarketcap=a, kraken=b,
                                deviation_pct=round(delta, 5), threshold_pct=limit)
    prior = BASE / ((now.date() - timedelta(days=1)).isoformat() + '.json')
    if prior.exists():
        old = json.loads(prior.read_text())
        for sym, value in prices.items():
            previous = float(old['coins'][sym]['display_usd'])
            if previous <= 0 or abs(value - previous) / previous > .25:
                raise Block(sym + ' price change over 25% vs previous day')
    run = os.environ['GITHUB_RUN_ID']
    attempt = os.environ.get('GITHUB_RUN_ATTEMPT', '1')
    out = BASE / 'telegram-sources' / day / (run + '-' + attempt)
    out.mkdir(parents=True, exist_ok=False)
    image_path, audit_path = out / (day + '.png'), out / (day + '.json')
    strings = render(prices, now, image_path)
    image = image_path.read_bytes()
    if not image.startswith(b'\x89PNG\r\n\x1a\n') or len(image) > 10_000_000:
        raise Block('Invalid Telegram image')
    digest = hashlib.sha256(image).hexdigest()
    caption_text = market_caption(context, now)
    caption = make_caption(caption_text)
    audit = dict(status='VALIDATED', date_sast=day, checked_at_sast=datetime.now(SAST).isoformat(),
                 coins=audit_coins, display_prices=strings, mode='INDEPENDENT_TELEGRAM',
                 image=dict(filename=image_path.name, sha256=digest, width=OUTPUT_SIZE[0], height=OUTPUT_SIZE[1]),
                 caption=caption_text, telegram_market_context=context)
    audit_path.write_text(json.dumps(audit, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    git('add', str(out.relative_to(REPO)))
    git('commit', '-m', 'Validate fresh independent Telegram Daily Prices ' + day)
    for i in range(3):
        git('fetch', 'origin', 'main')
        git('rebase', 'origin/main')
        try:
            git('push', 'origin', 'HEAD:main')
            break
        except subprocess.CalledProcessError:
            if i == 2:
                raise
    sha = git('rev-parse', 'HEAD')
    now = datetime.now(SAST)
    if now.date().isoformat() != day or not eligible(now) or not missing(day):
        return
    for sym, entry in audit_coins.items():
        for name in ('coinmarketcap', 'kraken'):
            checked(sym, name, entry[name]['usd'], entry[name]['updated_sast'])
            age = now - datetime.fromisoformat(entry[name]['updated_sast'])
            if not timedelta(0) <= age <= timedelta(minutes=4, seconds=15):
                raise Block('Fresh quote window insufficient for send')
    # Same durable reservation and exactly-once send as the existing mirror.
    source_receipt = dict(date_sast=day, source_commit=sha, source_image_sha256=digest, github_run_id=run)
    publish(REPO, api, chat, 'daily-rates', source_receipt, (audit, image, caption), now)
    receipt_path = BASE / 'telegram-publications' / (day + '.json')
    if receipt_path.exists():
        record = json.loads(receipt_path.read_text())
        if str(record.get('github_run_id')) == run:
            record['mode'] = 'INDEPENDENT_TELEGRAM'
            record['source_audit_path'] = str(audit_path.relative_to(REPO))
            record['upstream_run_id'] = None
            receipt_path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Do not expose provider URLs, credentials or Git stderr.
        print('::error::Independent Telegram Daily Prices blocked: ' + (str(exc) if isinstance(exc, Block) else type(exc).__name__), file=sys.stderr)
        sys.exit(1)
