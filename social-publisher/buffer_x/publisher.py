"""CoinoSwap X publishing via the pinned Buffer profile channel."""
from datetime import datetime, timedelta
import hashlib, json, os, re, subprocess, sys
from pathlib import Path
from time import sleep
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'social-publisher/buffer_instagram'))
from independent import daily, weekly, due_series, git, SAST
from publisher import jpeg_derivative, duplicate, validate_post, persist
from client import Buffer, Block, POST_FIELDS
from tag_ledger import TagReservation
from cta import select_cta
from campaign_urls import campaign_url
from schedule_policy import holiday, repeat_allowed

CHANNEL_ID='6b158d115ead0a865d347564'
ORG_ID='6b154a0d1b96fdd2e6ef9435'
PAGE='https://twitter.com/CoinoSwap'
NAMES={'daily-rates':'Daily Prices','why-swap':'Why Swap','weekly-gainers':'Weekly Top Gainers'}
# Owner confirmed X Premium on 2026-12-13; see docs/x/premium-publishing.md.
STANDARD_LIMIT=280
WHY_SWAP_LIMIT=800

def caption_limit(series):
    return WHY_SWAP_LIMIT if series=='why-swap' else STANDARD_LIMIT

def validate_caption_length(series,text):
    if not text or weighted_length(text)>caption_limit(series):
        raise Block('X caption exceeds campaign-specific editorial limit')

class XChannel(Buffer):
    def target(self):
        orgs=self.graphql('query XOrganizations { account { organizations { id } } }')['account']['organizations']
        if ORG_ID not in [o['id'] for o in orgs]:
            raise Block('CoinoSwap Buffer organization not accessible')
        channels=self.graphql('query XChannels($input: ChannelsInput!) { channels(input:$input) { id organizationId name service type externalLink timezone isDisconnected isLocked isQueuePaused allowedActions } }',
            {'input':{'organizationId':ORG_ID}})['channels']
        found=[c for c in channels if c.get('id')==CHANNEL_ID]
        if len(found)!=1: raise Block('Pinned X channel unavailable')
        c=found[0]
        if c.get('organizationId')!=ORG_ID or c.get('service') not in ('twitter','x') or c.get('type')!='profile' or c.get('externalLink','').rstrip('/').lower() not in ('https://twitter.com/coinoswap','https://x.com/coinoswap') or c.get('name','').lower()!='coinoswap':
            raise Block('X profile identity mismatch')
        if any(c.get(k) is not False for k in ('isDisconnected','isLocked','isQueuePaused')) or 'scheduleUpdates' not in c.get('allowedActions',[]):
            raise Block('X channel not ready')
        return c

    def create(self, channel, caption, asset_id, *, draft=False):
        if channel['id']!=CHANNEL_ID: raise Block('Wrong destination')
        result=self.graphql('mutation CoinoSwapX($input: CreatePostInput!) { createPost(input:$input) { ... on PostActionSuccess { post { '+POST_FIELDS+' } } ... on MutationError { message } } }',
            {'input':{'channelId':CHANNEL_ID,'text':caption,'schedulingType':'automatic','mode':'addToQueue' if draft else 'shareNow','saveToDraft':draft,'aiAssisted':True,'assets':[{'image':{'id':asset_id}}]}},write=True)['createPost']
        if not result.get('post'): raise Block('X creation rejected; reservation retained')
        return result['post']

def read_tag(tag):
    result=subprocess.run(['git','ls-remote','--exit-code','--refs','origin','refs/tags/'+tag],cwd=ROOT,capture_output=True,timeout=20)
    if result.returncode not in (0,2): raise Block('Reservation lookup failed')
    return result.returncode==0

def related_why_post(receipts, now, coin_key):
    """Most recent earlier, verified CoinoSwap X Why Swap post only."""
    candidates=[]
    for path in Path(receipts).glob('*.json'):
        try:
            if path.is_symlink() or path.stat().st_size>64000: continue
            r=json.loads(path.read_text())
            if (r.get('status')!='PUBLISHED' or r.get('verification')!='BUFFER_AUTOMATIC_SENT_READBACK'
                or r.get('platform')!='x' or r.get('provider')!='Buffer'
                or r.get('channel_id')!=CHANNEL_ID or r.get('organization_id')!=ORG_ID
                or r.get('campaign_key')!='why_swap' or r.get('date_sast')!=path.stem
                or not re.fullmatch(r'[0-9]{2}-[A-Z0-9]+',r.get('coin_key',''))
                or r['coin_key']==coin_key
                or not re.fullmatch(r'[a-zA-Z0-9_-]{6,100}',r.get('buffer_post_id',''))
                or not re.fullmatch(r'[0-9a-f]{64}',r.get('source_image_sha256',''))):
                continue
            stamp=datetime.fromisoformat(r['published_at_sast'])
            if stamp.utcoffset() is None or stamp.astimezone(SAST).date().isoformat()!=path.stem or stamp>=now:
                continue
            if stamp.astimezone(SAST).date()>=now.astimezone(SAST).date(): continue
            u=urlsplit(r['public_url'])
            match=re.fullmatch(r'/coinoswap/status/([0-9]{1,25})/?',u.path,re.I)
            if u.scheme!='https' or u.netloc not in ('x.com','www.x.com','twitter.com','www.twitter.com') or not match:
                continue
            candidates.append((stamp,'https://x.com/CoinoSwap/status/'+match.group(1)))
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            continue
    return max(candidates)[1] if candidates else None

def why_source(now, folder):
    from why_swap import QUEUE, coin_key, approved_artwork, caption, next_coin
    base=ROOT/'docs/why-swap'
    day=now.date().isoformat()
    today=[r for p in (base/'facebook-publications').glob('*.json') if (r:=json.loads(p.read_text())).get('date_sast')==day and r.get('status')=='PUBLISHED']
    if len(today)>1: raise Block('Ambiguous Why Swap coin')
    index=next((i for i in range(len(QUEUE)) if today and coin_key(i)==today[0].get('coin_key')),None)
    if index is None: index=next_coin(base,day)
    if index is None: return None
    seen={json.loads(p.read_text()).get('coin_key') for p in (base/'x-publications').glob('*.json')}
    while index<len(QUEUE) and coin_key(index) in seen: index+=1
    if index==len(QUEUE): return None
    if not repeat_allowed(base,coin_key(index),day): return None
    png,brand=approved_artwork(base,index)
    return dict(coin_key=coin_key(index),brand=brand,caption=caption(index,day,platform='x'),ticker=QUEUE[index][0],coin_name=QUEUE[index][1],related_post_url=related_why_post(base/'x-publications',now,coin_key(index))),png,None

def weighted_length(text):
    # Conservative bound: HTTPS URL uses 23 weighted characters; all non-ASCII
    # characters count as two. Apply the campaign-specific editorial limit.
    text=re.sub(r'https://[^\s]+', 'x'*23, text)
    return sum(1 if ord(c)<128 else 2 for c in text)

def x_caption(series,audit,context,now):
    cta=select_cta(now.date(),'x',series)
    if series=='daily-rates':
        prices=audit['display_prices']
        from prepare_rates import caption_intro
        body=(f"Your {now.day} {now.strftime('%B')} crypto price check 📊\n\n"
              + '\n'.join(f'${symbol}: {prices[symbol]}' for symbol in ('BTC','ETH','XMR'))
              + '\n\n'+caption_intro(now.date()))
    elif series=='why-swap':
        from buffer_linkedin.why_swap_caption import EDUCATION, educational_hook, TRANSITIONS, COMPARE, EXTRA_BENEFITS
        ticker,name=audit['ticker'],audit['coin_name']
        _,rehook,_,_,facts,_source=EDUCATION[ticker]
        n=now.date().toordinal()+2
        hook=educational_hook(ticker,now.date())
        points="\n".join(f"{i}. {fact}." for i,fact in enumerate(facts,1))
        transition=TRANSITIONS[n % len(TRANSITIONS)].format(ticker=ticker,name=name)
        benefits=COMPARE[n % len(COMPARE)]+" "+EXTRA_BENEFITS[n % len(EXTRA_BENEFITS)]
        body=(f"{hook}\n\n{rehook}\n\nHere's what makes {name} (${ticker}) interesting:\n\n"
              f"{points}\n\n{transition}\n\n{benefits}")
        cta=''
    else:
        body='📈 CoinoSwap Weekly Top Gainers\n\n'+'\n'.join(f"${c['symbol'].lstrip('$')} +{c['gain']:.1f}%" for c in audit['coins'])
    related=''
    if series=='why-swap' and audit.get('related_post_url'):
        link=audit['related_post_url']
        if not re.fullmatch(r'https://x\.com/CoinoSwap/status/[0-9]{1,25}',link):
            raise Block('Invalid related X post URL')
        # Keep the verified previous-post URL unlabeled: X renders the current artwork below it.
        related='\n\n'+link
    url=campaign_url('x',series,now.date(),audit.get('ticker'))
    destination=('Swap for '+audit['ticker']+': '+url) if series=='why-swap' else url
    footer='\n\n'+cta+'\n\n'+destination+'\n\n#CoinoSwap'
    if series=='why-swap':
        footer='\n\n💱 '+destination+'\n\n#CoinoSwap'
    text=body+footer+related
    if weighted_length(text)>STANDARD_LIMIT and series=='weekly-gainers':
        # The full names and rankings remain on the approved image.
        text='📈 CoinoSwap Weekly Top Gainers\n\nSee this week’s five leading assets in the artwork.'+footer
    validate_caption_length(series,text)
    return text

def prepare(series,now):
    day=now.date().isoformat()
    folder=ROOT/f'docs/{series}/x-sources/{day}/{os.environ["GITHUB_RUN_ID"]}-{os.environ.get("GITHUB_RUN_ATTEMPT","1")}'
    folder.mkdir(parents=True,exist_ok=False)
    result={'daily-rates':daily,'why-swap':why_source,'weekly-gainers':weekly}[series](now,folder)
    if result is None: return None
    audit,png,context=result
    digest=hashlib.sha256(png).hexdigest()
    if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png)>10_000_000: raise Block('Invalid PNG')
    audit.update(status='VALIDATED',date_sast=day,mode='INDEPENDENT_X',image_sha256=digest,caption=x_caption(series,audit,context,now))
    path=folder/(day+'.json')
    image=folder/(day+'.png')
    image.write_bytes(png)
    path.write_text(json.dumps(audit,ensure_ascii=False,indent=2)+'\n')
    git('add','-f','--',str(path.relative_to(ROOT)),str(image.relative_to(ROOT)))
    git('commit','-m','Validate X '+series+' '+day)
    for attempt in range(3):
        git('fetch','origin','main')
        git('rebase','origin/main')
        try:
            git('push','origin','HEAD:main')
            break
        except subprocess.CalledProcessError:
            if attempt==2: raise
    sha=git('rev-parse','HEAD')
    for p in (path,image):
        pinned=subprocess.check_output(['git','show',sha+':'+str(p.relative_to(ROOT))],cwd=ROOT,stderr=subprocess.DEVNULL,timeout=20)
        if pinned!=p.read_bytes(): raise Block('Pinned source mismatch')
    return audit,png,sha,str(path.relative_to(ROOT))

def verify_fresh(series,audit,now):
    if audit['date_sast']!=now.date().isoformat(): raise Block('Source date expired')
    if series=='daily-rates':
        for entry in audit['coins'].values():
            for provider in ('coinmarketcap','kraken'):
                if not timedelta(0)<=now-datetime.fromisoformat(entry[provider]['updated_sast'])<=timedelta(minutes=5):
                    raise Block('Price source expired')
    elif series=='weekly-gainers':
        if not timedelta(0)<=now-datetime.fromisoformat(audit['prepared_at_sast'])<=timedelta(minutes=15):
            raise Block('Weekly source expired')
        for coin in audit['coins']:
            if not timedelta(seconds=-60)<=now-datetime.fromisoformat(coin['quote_updated_at'])<=timedelta(minutes=15):
                raise Block('Weekly quote expired')

def promote(record,post,channel):
    validate_post(post,channel,caption=record['caption'],asset_id=record['buffer_asset_id'])
    state=post.get('status')
    record['buffer_status']=state
    if state=='sent':
        stamp=datetime.fromisoformat(post['sentAt'].replace('Z','+00:00'))
        link=post.get('externalLink','')
        url=urlsplit(link)
        if stamp.utcoffset() is None or url.scheme!='https' or url.netloc not in ('www.x.com','x.com','twitter.com','www.twitter.com') or not re.fullmatch(r'/coinoswap/status/[0-9]+/?',url.path,re.I):
            raise Block('X permalink or timestamp invalid')
        record.update(status='PUBLISHED',verification='BUFFER_AUTOMATIC_SENT_READBACK',published_at_sast=stamp.astimezone(SAST).isoformat(timespec='seconds'),public_url=link)
    elif state=='error': record['status']='FAILED'
    elif state in ('scheduled','sending'): record['status']='ACCEPTED'
    else: raise Block('Unexpected X delivery state')

def publish(series,now,api,channel,prepared,*,authorized_test_date=None):
    if holiday(now): raise Block('holiday blackout')
    day=now.date().isoformat()
    output=ROOT/f'docs/{series}/x-publications/{day}.json'
    tag=f'coinoswap-x-buffer-{series}-{day}'
    if output.exists() or read_tag(tag): return
    audit,png,sha,path=prepared
    if series=='why-swap' and not repeat_allowed(ROOT/'docs/why-swap',audit['coin_key'],day): raise Block('Why Swap repeat cooldown')
    caption=audit['caption']
    validate_caption_length(series,caption)
    posts=api.posts(channel,statuses=['scheduled','sending','sent','draft','needs_approval'],since=(now-timedelta(days=1)).isoformat())
    posts=[p for p in posts if not (p.get('status')=='draft' and p.get('text','').startswith('PRIVATE X FORMAT CHECK'))]
    if duplicate(posts,caption,series,day) or any((p.get('sentAt') or p.get('dueAt') or p.get('createdAt') or '').strip() and datetime.fromisoformat((p.get('sentAt') or p.get('dueAt') or p.get('createdAt')).replace('Z','+00:00')).astimezone(SAST).date().isoformat()==day and series=='daily-rates' and re.search(r'crypto price check|daily\s+(?:rates|prices)',p.get('text') or '',re.I) for p in posts): raise Block('Matching X post exists')
    if len(api.posts(channel,statuses=['scheduled','sending']))>=10: raise Block('Buffer queue full')
    jpeg=jpeg_derivative(png)
    asset=api.upload(channel,jpeg,f'coinoswap-x-{series}-{day}.jpg')
    api.asset(channel,asset)
    now=datetime.now(SAST)
    verify_fresh(series,audit,now)
    if authorized_test_date is not None:
        if series != 'daily-rates' or authorized_test_date != now.date().isoformat() or day != authorized_test_date:
            raise Block('One-time test date or series mismatch')
    elif series not in due_series(now):
        raise Block('Scheduled recovery window expired')
    TagReservation(ROOT)._reserve_tag(tag,request_id=None)
    post=api.create(channel,caption,asset)
    record=dict(status='ACCEPTED',platform='x',provider='Buffer',post_name=NAMES[series],campaign_key=series.replace('-','_') if series!='weekly-gainers' else 'weekly_gainers',date_sast=day,buffer_post_id=post['id'],buffer_asset_id=asset,channel_id=CHANNEL_ID,organization_id=ORG_ID,caption=caption,source_commit=sha,source_audit_path=path,source_image_sha256=audit['image_sha256'],derivative_sha256=hashlib.sha256(jpeg).hexdigest(),reservation_tag=tag,github_run_id=os.environ.get('GITHUB_RUN_ID'),mode='MANUAL_LIVE_TEST' if authorized_test_date else 'INDEPENDENT_X',created_at_sast=now.isoformat())
    if audit.get('coin_key'): record['coin_key']=audit['coin_key']
    if audit.get('related_post_url'): record['related_post_url']=audit['related_post_url']
    persist(output,record)
    for _ in range(5):
        promote(record,api.post(post['id']),channel)
        persist(output,record)
        if record['status']=='PUBLISHED': return
        if record['status']=='FAILED': raise Block('X delivery failed; reservation retained')
        sleep(5)
    raise Block('X accepted but not yet confirmed; do not resend')

def main():
    now=datetime.now(SAST)
    day=now.date().isoformat()
    failed=False
    for series in due_series(now):
        try:
            if (ROOT/f'docs/{series}/x-publications/{day}.json').exists(): continue
            if read_tag(f'coinoswap-x-buffer-{series}-{day}'): raise Block('Reserved without receipt; inspect Buffer')
            api=XChannel()
            channel=api.target()
            proof=json.loads((ROOT/'docs/x/draft-check.json').read_text())
            if proof.get('status')!='PRIVATE_DRAFT_VERIFIED' or proof.get('channel_id')!=CHANNEL_ID: raise Block('Private draft proof required')
            prepared=prepare(series,datetime.now(SAST))
            if prepared is not None: publish(series,datetime.now(SAST),api,channel,prepared)
        except Exception as exc:
            failed=True
            print('::error::'+series+': '+(str(exc) if isinstance(exc,Block) else type(exc).__name__))
    if failed: sys.exit(1)

if __name__=='__main__': main()
