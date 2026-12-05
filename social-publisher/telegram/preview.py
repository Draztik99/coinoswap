"""Fresh Telegram Daily Prices preview. No Telegram or Facebook API calls."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timedelta

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'daily-rates'))
from prepare_rates import SAST, COINS, cmc, kraken, caption_intro, Block
from render_rates import render

def main():
    primary = cmc(os.environ['CMC_API_KEY'])
    secondary = kraken()
    now = datetime.now(SAST)
    values, audits = {}, {}
    for symbol, (_, _, limit) in COINS.items():
        p, q = primary[symbol], secondary[symbol]
        deviation = abs(p['usd'] - q['usd']) / p['usd'] * 100
        if deviation > limit:
            raise Block(symbol + ' sources disagree; no preview')
        for quote in (p, q):
            if not timedelta(seconds=-30) <= now - datetime.fromisoformat(quote['updated_sast']) <= timedelta(minutes=5):
                raise Block(symbol + ' stale quote; no preview')
        values[symbol] = p['usd']
        audits[symbol] = dict(coinmarketcap=p, kraken=q, deviation_pct=round(deviation, 5))
    run_id = os.environ['GITHUB_RUN_ID']
    if not run_id.isdigit():
        raise Block('invalid run identifier')
    folder = REPO / 'docs/telegram-preview' / run_id
    folder.mkdir(parents=True, exist_ok=False)
    image_path = folder / 'daily-prices.png'
    display = render(values, now, image_path)
    caption = (
        f"Your {now.day} {now.strftime('%B')} crypto price check 📊\n\n"
        f"Bitcoin ($BTC): {display['BTC']}\n"
        f"Ethereum ($ETH): {display['ETH']}\n"
        f"Monero ($XMR): {display['XMR']}\n\n"
        f"{caption_intro(now.date())}\n"
        "Compare offers and swap in one place.\n\n"
        "No account needed.\n\n"
        "👉 https://www.coinoswap.com/"
    )
    spec = importlib.util.spec_from_file_location('telegram_publisher', REPO / 'social-publisher/telegram/publisher.py')
    publisher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(publisher)
    html_caption = publisher.make_caption(caption)
    done = datetime.now(SAST)
    for observations in audits.values():
        for source in ('coinmarketcap', 'kraken'):
            if done - datetime.fromisoformat(observations[source]['updated_sast']) > timedelta(minutes=5):
                raise Block('quotes expired during rendering')
    record = dict(status='PREVIEW_ONLY_NOT_PUBLISHED', checked_at_sast=done.isoformat(timespec='seconds'),
        date_sast=now.date().isoformat(), display_prices=display, coins=audits, caption=caption,
        telegram_html=html_caption, image_sha256=hashlib.sha256(image_path.read_bytes()).hexdigest(),
        footer_links=publisher.FOOTER_LINKS, github_run_id=run_id)
    (folder / 'daily-prices.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n')
    (folder / 'telegram-caption.html').write_text(html_caption)
    print(json.dumps(dict(checked_at_sast=record['checked_at_sast'], display_prices=display, preview_path=str(folder.relative_to(REPO)))))
    with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
        output.write(f"folder={folder.relative_to(REPO)}\n")

if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('::error::Fresh preview preparation failed; no post sent.', file=sys.stderr)
        raise SystemExit(1)
