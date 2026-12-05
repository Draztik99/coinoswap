"""One user-authorized Telegram Daily Prices test for 2026-12-05."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timedelta
from publisher import Telegram, preflight, publish, Block, SAST, timestamp, make_caption
from tag_ledger import TagReservation

REPO = Path(__file__).resolve().parents[2]

def main():
    now = datetime.now(SAST)
    if now.date().isoformat() != '2026-12-05' or os.getenv('TELEGRAM_TEST_APPROVED') != '2026-12-05':
        raise Block('One-time approval is date-bound; no post sent')
    run_id = os.environ['GITHUB_RUN_ID']
    folder = REPO / 'docs/telegram-preview' / run_id
    audit = json.loads((folder / 'daily-prices.json').read_text())
    image = (folder / 'daily-prices.png').read_bytes()
    if audit['date_sast'] != now.date().isoformat() or hashlib.sha256(image).hexdigest() != audit['image_sha256']:
        raise Block('Fresh approved test asset mismatch')
    if audit['telegram_html'] != make_caption(audit['caption']):
        raise Block('Caption or approved footer mismatch')
    for symbol in ('BTC', 'ETH', 'XMR'):
        for provider in ('coinmarketcap', 'kraken'):
            age = now - timestamp(audit['coins'][symbol][provider]['updated_sast'])
            if not timedelta(seconds=-30) <= age <= timedelta(minutes=5):
                raise Block('Test prices expired; no send')
    api = Telegram(os.environ['COINOSWAP_TELEGRAM_BOT_TOKEN'])
    chat = preflight(api, '@coinoswap')
    output = REPO / 'docs/daily-rates/telegram-publications/2026-12-05.json'
    if output.exists():
        raise Block('Telegram Daily Prices already published today; no duplicate test')
    # A fixed approval reservation blocks reuse of the same user request.
    TagReservation(REPO)._reserve_tag('coinoswap-telegram-approved-test-2026-12-05', request_id=None)
    sha = subprocess.check_output(['git','rev-parse','HEAD'], cwd=REPO, text=True).strip()
    receipt = dict(date_sast='2026-12-05', source_commit=sha,
        source_image_sha256=audit['image_sha256'], github_run_id='manual-telegram-test-' + run_id)
    source_audit = dict(audit, telegram_market_context=audit['market_context'])
    publish(REPO, api, chat, 'daily-rates', receipt,
        (source_audit, image, audit['telegram_html']), now)
    if not output.exists():
        raise Block('Send skipped or blocked by reservation; inspect original run, never resend')
    record = json.loads(output.read_text())
    if str(record.get('github_run_id')) != run_id:
        raise Block('Receipt does not match this authorized test')
    record['mode'] = 'MANUAL_TELEGRAM_TEST'
    record['source_path'] = str(folder.relative_to(REPO))
    output.write_text(json.dumps(record, indent=2, ensure_ascii=False) + '\n')
    print('Telegram confirmed test post: ' + record.get('public_url',''))
    with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as summary:
        summary.write('Published one approved Telegram test: ' + record.get('public_url','') + '\n')

if __name__ == '__main__':
    try:
        main()
    except Block as exc:
        print('::error::' + str(exc), file=sys.stderr)
        raise SystemExit(1)
    except Exception:
        print('::error::Test stopped; inspect channel, receipt and reservation before any retry.', file=sys.stderr)
        raise SystemExit(1)
