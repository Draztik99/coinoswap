"""Independent Instagram scheduling and fresh source preparation; never calls Facebook."""
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from publisher import ROOT, SAST, Buffer, Block, publish
from market_context import fetch_context
from prepare_rates import COINS, kraken, render, OUTPUT_SIZE
from posting_slots import slot_for_date, holiday
from schedule_policy import repeat_allowed

sys.path.insert(0, str(ROOT / 'weekly-gainers'))

def due_series(now):
    if holiday(now): return []
    h, m = slot_for_date(now.date())
    slots = [('daily-rates', h, m, True), ('why-swap', 10, 30, now.weekday() < 5),
             ('weekly-gainers', 15, 0, now.weekday() == 4)]
    return [series for series, hour, minute, allowed in slots
            if allowed and now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            <= now <= now.replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(hours=2)]

def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, stderr=subprocess.DEVNULL,
                                   text=True, timeout=30).strip()

def eligible(series, day):
    path = ROOT / f'docs/{series}/instagram-publications/{day}.json'
    if path.exists():
        return False
    tag = f'coinoswap-instagram-buffer-{series}-{day}'
    lookup = subprocess.run(['git','ls-remote','--exit-code','--refs','origin','refs/tags/'+tag],
                            cwd=ROOT, capture_output=True, timeout=20)
    if lookup.returncode == 0:
        raise Block(series + ': reserved delivery without receipt; reconcile before retry')
    if lookup.returncode != 2:
        raise Block('Reservation lookup failed')
    return True

def daily(now, folder):
    context = fetch_context()
    secondary = kraken()
    prices, coins = {}, {}
    for symbol, (_, _, limit) in COINS.items():
        a, b = context['coins'][symbol], secondary[symbol]
        delta = 100 * abs(a['usd'] - b['usd']) / a['usd']
        if delta > limit:
            raise Block(symbol + ' source deviation exceeds limit')
        prices[symbol] = a['usd']
        coins[symbol] = dict(display_usd=round(a['usd'],2), coinmarketcap=a, kraken=b,
                             deviation_pct=round(delta,5), threshold_pct=limit)
    prior = ROOT / 'docs/daily-rates' / ((now.date()-timedelta(days=1)).isoformat()+'.json')
    if prior.exists():
        old = json.loads(prior.read_text())
        for symbol, price in prices.items():
            previous = float(old['coins'][symbol]['display_usd'])
            if previous <= 0 or abs(price-previous)/previous > .25:
                raise Block(symbol + ' price change over 25% vs previous day')
    path = folder / (now.date().isoformat()+'.png')
    display = render(prices, now, path)
    png = path.read_bytes()
    audit = dict(coins=coins, display_prices=display, instagram_market_context=context,
                 image=dict(filename=path.name, width=OUTPUT_SIZE[0], height=OUTPUT_SIZE[1],
                            sha256=hashlib.sha256(png).hexdigest()))
    return audit, png, context

def why(now, folder):
    from why_swap import QUEUE, coin_key, approved_artwork, caption, next_coin
    from cta import select_cta
    base = ROOT / 'docs/why-swap'
    day = now.date().isoformat()
    # Align to today's approved campaign when available, but never require a Facebook send.
    current = [json.loads(p.read_text()) for p in (base/'facebook-publications').glob('*.json')]
    today = [r for r in current if r.get('date_sast') == day and r.get('status') == 'PUBLISHED']
    if len(today) > 1:
        raise Block('Ambiguous same-day Why Swap selection')
    index = next((i for i in range(len(QUEUE)) if today and coin_key(i)==today[0].get('coin_key')), None)
    if index is None:
        index = next_coin(base, day)
    if index is None:
        print('Why Swap queue complete or no approved selection')
        return None
    seen = set()
    for p in (base/'instagram-publications').glob('*.json'):
        r = json.loads(p.read_text())
        if r.get('status') in ('PUBLISHED','ACCEPTED','FAILED') and r.get('coin_key'):
            seen.add(r['coin_key'])
    while index < len(QUEUE) and coin_key(index) in seen:
        index += 1
    if index == len(QUEUE):
        print('Instagram Why Swap queue complete')
        return None
    if not repeat_allowed(base,coin_key(index),day): return None
    png, brand = approved_artwork(base, index)
    return dict(coin_key=coin_key(index), brand=brand, caption=caption(index,day,platform='instagram'),
                cta_text=select_cta(now.date(),'instagram','why-swap')), png, None

def weekly(now, folder):
    import weekly_gainers
    weekly_gainers.ROOT = folder
    audit = weekly_gainers.prepare(now)
    return audit, (folder/(now.date().isoformat()+'.png')).read_bytes(), None

def source(series, now):
    day = now.date().isoformat()
    folder = ROOT / f'docs/{series}/instagram-sources/{day}/{os.environ["GITHUB_RUN_ID"]}-{os.environ.get("GITHUB_RUN_ATTEMPT","1")}'
    folder.mkdir(parents=True, exist_ok=False)
    result = {'daily-rates': daily, 'why-swap': why, 'weekly-gainers': weekly}[series](now,folder)
    if result is None:
        return None
    audit, png, context = result
    digest = hashlib.sha256(png).hexdigest()
    if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png)>10_000_000:
        raise Block('Invalid source image')
    audit.update(status='VALIDATED', date_sast=day, mode='INDEPENDENT_INSTAGRAM',
                 checked_at_sast=datetime.now(SAST).isoformat(), image_sha256=digest)
    (folder/(day+'.png')).write_bytes(png)
    path = folder/(day+'.json')
    path.write_text(json.dumps(audit,indent=2,ensure_ascii=False)+'\n')
    git('add','-f','--',str(path.relative_to(ROOT)),str((folder/(day+'.png')).relative_to(ROOT)))
    staged = subprocess.run(['git','diff','--cached','--quiet'],cwd=ROOT)
    if staged.returncode == 1:
        git('commit','-m','Validate independent Instagram '+series+' '+day)
    elif staged.returncode != 0:
        raise Block('Could not inspect staged source')
    # A no-op commit is safe only if both exact files already exist at HEAD.
    for local in (path,folder/(day+'.png')):
        pinned = subprocess.check_output(['git','show','HEAD:'+str(local.relative_to(ROOT))],cwd=ROOT,stderr=subprocess.DEVNULL,timeout=20)
        if pinned != local.read_bytes():
            raise Block('Pinned source does not match generated bytes')
    for attempt in range(3):
        git('fetch','origin','main')
        git('rebase','origin/main')
        try:
            git('push','origin','HEAD:main')
            break
        except subprocess.CalledProcessError:
            if attempt==2: raise
    receipt = dict(date_sast=day, source_commit=git('rev-parse','HEAD'),
                   source_image_sha256=digest, github_run_id=None,
                   mode='INDEPENDENT_INSTAGRAM', source_audit_path=str(path.relative_to(ROOT)))
    return receipt,(audit,png,''),context

def main():
    now = datetime.now(SAST)
    day = now.date().isoformat()
    failed = False
    for series in due_series(now):
        try:
            if not eligible(series,day):
                continue
            api = Buffer()
            channel = api.target()
            proof = json.loads((ROOT/'docs/instagram/draft-check.json').read_text())
            if proof.get('status')!='PRIVATE_DRAFT_VERIFIED' or proof.get('channel_id')!=channel['id']:
                raise Block('Verified private image draft required')
            prepared = source(series,datetime.now(SAST))
            if prepared is None: continue
            receipt, payload, context = prepared
            now = datetime.now(SAST)
            if now.date().isoformat()!=day or series not in due_series(now):
                raise Block('Publishing window elapsed')
            publish(ROOT,api,channel,series,receipt,payload,now,context=context)
        except Exception as exc:
            failed = True
            print('::error::'+series+': '+(str(exc) if isinstance(exc,Block) else type(exc).__name__))
    if failed: sys.exit(1)

if __name__ == '__main__':
    main()
