"""Independent Telegram Why Swap and Weekly Top Gainers. No Facebook receipts or sends."""
from datetime import date, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from publisher import Telegram, preflight, publish, make_caption, SAST, Block
from schedule_policy import holiday, repeat_allowed, due_campaigns

REPO = Path(__file__).resolve().parents[2]
# Cutover approved campaign position: ZEC, following SOL, TAO and LYX.
START = date(2026, 12, 7)
FIRST_INDEX = 3

def campaign_index(day, length):
    if day < START or day.weekday() >= 5 or holiday(day):
        return None
    index = FIRST_INDEX + sum((START+timedelta(days=i)).weekday()<5 and not holiday(START+timedelta(days=i)) for i in range((day-START).days))
    return index if index < length else None

def due_series(now):
    return [s for s in due_campaigns(now) if s!='daily-rates']

def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO, stderr=subprocess.DEVNULL,
                                   text=True, timeout=30).strip()

def missing(series, day):
    if (REPO / f'docs/{series}/telegram-publications/{day}.json').exists():
        return False
    tag = f'coinoswap-telegram-{series}-{day}'
    lookup = subprocess.run(['git','ls-remote','--exit-code','--refs','origin','refs/tags/'+tag],
                            cwd=REPO,capture_output=True,timeout=20)
    if lookup.returncode == 0:
        raise Block('Telegram reservation exists without local receipt; reconcile before retry')
    if lookup.returncode != 2:
        raise Block('Telegram reservation lookup failed')
    return True

def why(now, folder):
    from why_swap import QUEUE, approved_artwork, coin_key
    from buffer_linkedin.why_swap_caption import educational_why_swap
    from campaign_hashtags import apply_hashtags
    index = campaign_index(now.date(), len(QUEUE))
    if now.date()>=START and now.weekday()<5 and not holiday(now):
        # Resume from the last confirmed local campaign rather than consume a
        # queue entry on a skipped holiday, failed day, or repeat cooldown.
        history=[]
        for p in (REPO/'docs/why-swap/telegram-publications').glob('*.json'):
            r=json.loads(p.read_text())
            if r.get('status')=='PUBLISHED' and r.get('date_sast','')<now.date().isoformat():
                history.extend(i for i in range(len(QUEUE)) if coin_key(i)==r.get('coin_key'))
        if history:
            index=max(history)+1
            if index>=len(QUEUE): index=None
    if index is None:
        print('Why Swap campaign ended or outside scheduled dates; no replay.')
        return None
    key = coin_key(index)
    # Own channel history only; never wait for or read a Facebook receipt.
    for p in (REPO/'docs/why-swap/telegram-publications').glob('*.json'):
        r = json.loads(p.read_text())
        if r.get('coin_key') == key:
            raise Block('Why Swap asset already recorded on Telegram')
    if not repeat_allowed(REPO/'docs/why-swap',key,now.date()): return None
    png, brand = approved_artwork(REPO/'docs/why-swap', index)
    ticker,name,_ = QUEUE[index]
    text = educational_why_swap(ticker,name,now.date(),'telegram')
    text = apply_hashtags(text,'why-swap',ticker=ticker,platform='telegram',day=now.date())
    return dict(coin_key=key,brand=brand,caption=text),png

def weekly(now, folder):
    sys.path.insert(0,str(REPO/'weekly-gainers'))
    import weekly_gainers
    previous = weekly_gainers.ROOT
    try:
        weekly_gainers.ROOT = folder
        audit = weekly_gainers.prepare(now)
        png = (folder/(now.date().isoformat()+'.png')).read_bytes()
    finally:
        weekly_gainers.ROOT = previous
    audit['caption'] = weekly_gainers.caption(audit['coins'],now.date(),platform='telegram')
    from cta import select_cta
    audit['cta_text'] = select_cta(now.date(),'telegram','weekly-gainers')
    return audit,png

def check_source(series, audit, png, now):
    if audit.get('status') != 'VALIDATED' or audit.get('date_sast') != now.date().isoformat():
        raise Block('Same-day validated Telegram source required')
    if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png)>10_000_000:
        raise Block('Telegram source must be PNG below 10 MB')
    if hashlib.sha256(png).hexdigest() != audit.get('image_sha256'):
        raise Block('Telegram source checksum mismatch')
    if series=='weekly-gainers':
        age=now-datetime.fromisoformat(audit['prepared_at_sast'])
        if not timedelta(0)<=age<=timedelta(minutes=15):
            raise Block('Weekly Gainers source expired')
        for c in audit['coins']:
            age=now-datetime.fromisoformat(c['quote_updated_at'])
            if not timedelta(seconds=-60)<=age<=timedelta(minutes=15):
                raise Block('Weekly Gainers quote expired')
    from campaign_urls import ticker_from_key
    ticker = ticker_from_key(audit['coin_key']) if series == 'why-swap' else None
    ranked_assets = tuple(c.get('symbol', '') for c in audit['coins']) if series == 'weekly-gainers' else ()
    return make_caption(audit['caption'], series=series, ticker=ticker, ranked_assets=ranked_assets, day=now.date())

def prepare(series, now):
    day=now.date().isoformat()
    folder=REPO/f'docs/{series}/telegram-sources/{day}/{os.environ["GITHUB_RUN_ID"]}-{os.environ.get("GITHUB_RUN_ATTEMPT","1")}'
    folder.mkdir(parents=True,exist_ok=False)
    result={'why-swap':why,'weekly-gainers':weekly}[series](now,folder)
    if result is None: return None
    audit,png=result
    digest=hashlib.sha256(png).hexdigest()
    if series=='weekly-gainers' and audit.get('image_sha256')!=digest:
        raise Block('Weekly renderer hash mismatch')
    audit.update(status='VALIDATED',date_sast=day,image_sha256=digest,
                 mode='INDEPENDENT_TELEGRAM',checked_at_sast=datetime.now(SAST).isoformat())
    check_source(series,audit,png,datetime.now(SAST))
    image=folder/(day+'.png')
    path=folder/(day+'.json')
    image.write_bytes(png)
    path.write_text(json.dumps(audit,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    git('add','-f','--',str(path.relative_to(REPO)),str(image.relative_to(REPO)))
    git('commit','-m','Validate independent Telegram '+series+' '+day)
    for attempt in range(3):
        git('fetch','origin','main')
        git('rebase','origin/main')
        try:
            git('push','origin','HEAD:main')
            break
        except subprocess.CalledProcessError:
            if attempt==2: raise
    sha=git('rev-parse','HEAD')
    for local in (path,image):
        pinned=subprocess.check_output(['git','show',sha+':'+str(local.relative_to(REPO))],
                                       cwd=REPO,stderr=subprocess.DEVNULL,timeout=20)
        if pinned!=local.read_bytes():
            raise Block('Immutable Telegram source mismatch')
    receipt=dict(date_sast=day,source_commit=sha,source_image_sha256=digest,
                 github_run_id=None,mode='INDEPENDENT_TELEGRAM',
                 source_audit_path=str(path.relative_to(REPO)))
    return receipt,audit,png

def deliver(series, now):
    day=now.date().isoformat()
    if not missing(series,day): return
    api=Telegram(os.getenv('COINOSWAP_TELEGRAM_BOT_TOKEN'))
    chat=preflight(api,'@coinoswap')
    prepared=prepare(series,now)
    if prepared is None: return
    receipt,audit,png=prepared
    now=datetime.now(SAST)
    if now.date().isoformat()!=day or series not in due_series(now):
        raise Block('Telegram publishing window expired')
    if not missing(series,day): return
    caption=check_source(series,audit,png,now)
    publish(REPO,api,chat,series,receipt,(audit,png,caption),now)

def main():
    failed=False
    for series in due_series(datetime.now(SAST)):
        try:
            deliver(series,datetime.now(SAST))
        except Exception as exc:
            failed=True
            print('::error::'+series+': '+(str(exc) if isinstance(exc,Block) else type(exc).__name__),file=sys.stderr)
    if failed: sys.exit(1)

if __name__=='__main__':
    main()
