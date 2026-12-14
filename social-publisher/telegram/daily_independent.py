"""Independent, fresh, once-per-day Telegram Daily Prices delivery."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import re
from datetime import datetime, timedelta

from publisher import Telegram, preflight, publish, make_caption, SAST, Block, FOOTER_LINKS
from market_context import fetch_context, market_caption, select_focus
from prepare_rates import COINS, kraken, checked, render, OUTPUT_SIZE
from posting_slots import slot_for_date, holiday
from schedule_policy import due_campaigns
from public_reconcile import read_daily_post, PublicChannelUnavailable

REPO = Path(__file__).resolve().parents[2]
BASE = REPO / 'docs/daily-rates'

def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO, stderr=subprocess.DEVNULL, timeout=25, text=True).strip()

def eligible(now):
    return 'daily-rates' in due_campaigns(now)

def remote_tag_exists(tag):
    result = subprocess.run(
        ['git', 'ls-remote', '--exit-code', '--refs', 'origin', 'refs/tags/' + tag],
        cwd=REPO, capture_output=True, timeout=20
    )
    if result.returncode == 0:
        return True
    if result.returncode == 2:
        return False
    raise Block('Telegram reservation lookup unavailable; no send attempted')


def write_readback_receipt(day, post):
    """Reconstruct a receipt only from the immutable reserved source and public channel evidence."""
    tag = 'coinoswap-telegram-daily-rates-' + day
    local_tag = subprocess.run(
        ['git', 'rev-parse', '--verify', tag],
        cwd=REPO, capture_output=True, timeout=15
    )
    if local_tag.returncode != 0:
        fetched = subprocess.run(
            ['git', 'fetch', 'origin', f'refs/tags/{tag}:refs/tags/{tag}'],
            cwd=REPO, capture_output=True, timeout=25
        )
        if fetched.returncode != 0:
            raise Block('reserved Telegram source tag could not be fetched')
    source_commit = git('rev-parse', f'{tag}^{{}}')
    candidates = sorted((BASE / 'telegram-sources' / day).glob('*/' + day + '.json'))
    selected = None
    for candidate in candidates:
        relative = candidate.relative_to(REPO).as_posix()
        try:
            git('cat-file', '-e', f'{source_commit}:{relative}')
            audit = json.loads(git('show', f'{source_commit}:{relative}'))
            image_path = candidate.with_suffix('.png')
            if audit.get('status') != 'VALIDATED' or audit.get('date_sast') != day or not image_path.exists():
                continue
            digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
            expected = audit.get('image', {}).get('sha256')
            if digest != expected:
                continue
            selected = (candidate, relative, audit, digest)
            break
        except Exception:
            continue
    if selected is None:
        raise Block('public Telegram post found, but its immutable source could not be verified; no resend')
    candidate, relative, audit, digest = selected
    run_attempt = candidate.parent.name
    match = re.fullmatch(r'([0-9]+)-([0-9]+)', run_attempt)
    if not match:
        raise Block('reserved Telegram source run identity is invalid')
    market = audit.get('telegram_market_context', {})
    coins = market.get('coins', {})
    focus = select_focus(coins) if coins else None
    caption = make_caption(audit.get('caption', ''), series='daily-rates', ticker=focus, day=datetime.fromisoformat(day).date())
    folder = BASE / 'telegram-publications'
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / (day + '.json')
    record = dict(
        status='PUBLISHED', platform='telegram', post_name='Daily Prices', date_sast=day,
        provider_post_id=int(post['message_id']), source_commit=source_commit,
        source_image_sha256=digest, reservation_tag=tag,
        published_at_sast=post['published_at_sast'], github_run_id=match.group(1),
        upstream_run_id=None, verification='TELEGRAM_PUBLIC_CHANNEL_READBACK',
        footer_links=[url for _, url in FOOTER_LINKS],
        mode='INDEPENDENT_TELEGRAM', source_audit_path=relative,
        reconciled_by_run_id=os.getenv('GITHUB_RUN_ID'),
        telegram_caption_html=caption,
        hashtags=re.findall(r'(?<!\S)#[A-Za-z0-9_]+', caption),
        market_context=market,
        public_url=f"https://t.me/coinoswap/{int(post['message_id'])}",
    )
    if not output.exists():
        with output.open('x', encoding='utf-8') as handle:
            json.dump(record, handle, indent=2, ensure_ascii=False)
            handle.write('\n')
    print(f"Daily Prices: Telegram public channel confirms existing post #{post['message_id']}; receipt reconstructed, no resend")


def missing(day):
    output = BASE / 'telegram-publications' / (day + '.json')
    if output.exists():
        print('Telegram receipt exists; no duplicate')
        return 'recorded'
    tag = 'coinoswap-telegram-daily-rates-' + day
    if not remote_tag_exists(tag):
        return 'new'
    # The original send had an unknown response. Reconcile the public channel
    # before authorising one controlled recovery send.
    try:
        post = read_daily_post(day)
    except PublicChannelUnavailable as exc:
        raise Block(str(exc) + '; original reservation retained, no resend') from None
    if post:
        write_readback_receipt(day, post)
        return 'recorded'
    recovery_tag = tag + '-recovery-1'
    if remote_tag_exists(recovery_tag):
        raise Block('one controlled recovery was already reserved; public readback shows no post, so no second resend')
    return 'recover'

def main():
    now = datetime.now(SAST)
    day = now.date().isoformat()
    if not eligible(now):
        return
    state = missing(day)
    if state == 'recorded':
        return
    existing_reservation = state == 'recover'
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
    caption = make_caption(caption_text, series='daily-rates', ticker=select_focus(context['coins']), day=now.date())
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
    if now.date().isoformat() != day or not eligible(now):
        return
    post_commit_state = missing(day)
    if post_commit_state == 'recorded':
        return
    if existing_reservation and post_commit_state != 'recover':
        raise Block('reservation state changed during recovery; no send attempted')
    if not existing_reservation and post_commit_state != 'new':
        raise Block('a Telegram reservation appeared during preparation; no send attempted')
    for sym, entry in audit_coins.items():
        for name in ('coinmarketcap', 'kraken'):
            checked(sym, name, entry[name]['usd'], entry[name]['updated_sast'])
            age = now - datetime.fromisoformat(entry[name]['updated_sast'])
            if not timedelta(0) <= age <= timedelta(minutes=4, seconds=15):
                raise Block('Fresh quote window insufficient for send')
    # If the first send had an unknown outcome, check the public channel again
    # immediately before the one permitted recovery send.
    if existing_reservation:
        try:
            existing_post = read_daily_post(day)
        except PublicChannelUnavailable as exc:
            raise Block(str(exc) + '; original reservation retained, no resend') from None
        if existing_post:
            write_readback_receipt(day, existing_post)
            return
        if remote_tag_exists('coinoswap-telegram-daily-rates-' + day + '-recovery-1'):
            raise Block('controlled recovery was already reserved; no second resend')
    source_receipt = dict(date_sast=day, source_commit=sha, source_image_sha256=digest, github_run_id=run,
                          mode='INDEPENDENT_TELEGRAM', source_audit_path=str(audit_path.relative_to(REPO)))
    publish(REPO, api, chat, 'daily-rates', source_receipt, (audit, image, caption), now,
            existing_reservation=existing_reservation)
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
