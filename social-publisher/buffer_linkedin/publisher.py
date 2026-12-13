"""CoinoSwap LinkedIn publishing via the pinned Buffer company channel."""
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
from campaign_urls import retag,ticker_from_key
from schedule_policy import holiday, repeat_allowed

CHANNEL_ID='6b154be75ead0a865d310410'
ORG_ID='6b154a0d1b96fdd2e6ef9435'
PAGE='https://www.linkedin.com/company/104669673'
NAMES={'daily-rates':'Daily Prices','why-swap':'Why Swap','weekly-gainers':'Weekly Top Gainers'}

class LinkedIn(Buffer):
    def target(self):
        orgs=self.graphql('query LinkedInOrganizations { account { organizations { id } } }')['account']['organizations']
        if ORG_ID not in [o['id'] for o in orgs]:
            raise Block('CoinoSwap Buffer organization not accessible')
        channels=self.graphql('query LinkedInChannels($input: ChannelsInput!) { channels(input:$input) { id organizationId name service type externalLink timezone isDisconnected isLocked isQueuePaused allowedActions } }',
            {'input':{'organizationId':ORG_ID}})['channels']
        found=[c for c in channels if c.get('id')==CHANNEL_ID]
        if len(found)!=1: raise Block('Pinned LinkedIn channel unavailable')
        c=found[0]
        if c.get('organizationId')!=ORG_ID or c.get('service')!='linkedin' or c.get('type')!='page' or c.get('externalLink','').rstrip('/')!=PAGE or c.get('name','').lower()!='coinoswap':
            raise Block('LinkedIn company page identity mismatch')
        if any(c.get(k) is not False for k in ('isDisconnected','isLocked','isQueuePaused')) or 'scheduleUpdates' not in c.get('allowedActions',[]):
            raise Block('LinkedIn channel not ready')
        return c

    def create(self, channel, caption, asset_id, *, draft=False):
        if channel['id']!=CHANNEL_ID: raise Block('Wrong destination')
        result=self.graphql('mutation CoinoSwapLinkedIn($input: CreatePostInput!) { createPost(input:$input) { ... on PostActionSuccess { post { '+POST_FIELDS+' } } ... on MutationError { message } } }',
            {'input':{'channelId':CHANNEL_ID,'text':caption,'schedulingType':'automatic','mode':'addToQueue' if draft else 'shareNow','saveToDraft':draft,'aiAssisted':True,'assets':[{'image':{'id':asset_id}}]}},write=True)['createPost']
        if not result.get('post'): raise Block('LinkedIn creation rejected; reservation retained')
        return result['post']

def read_tag(tag):
    result=subprocess.run(['git','ls-remote','--exit-code','--refs','origin','refs/tags/'+tag],cwd=ROOT,capture_output=True,timeout=20)
    if result.returncode not in (0,2): raise Block('Reservation lookup failed')
    return result.returncode==0

def why_source(now, folder):
    from why_swap import QUEUE, coin_key, approved_artwork, caption, next_coin
    base=ROOT/'docs/why-swap'
    day=now.date().isoformat()
    today=[r for p in (base/'facebook-publications').glob('*.json') if (r:=json.loads(p.read_text())).get('date_sast')==day and r.get('status')=='PUBLISHED']
    if len(today)>1: raise Block('Ambiguous Why Swap coin')
    index=next((i for i in range(len(QUEUE)) if today and coin_key(i)==today[0].get('coin_key')),None)
    if index is None: index=next_coin(base,day)
    if index is None: return None
    seen={json.loads(p.read_text()).get('coin_key') for p in (base/'linkedin-publications').glob('*.json')}
    while index<len(QUEUE) and coin_key(index) in seen: index+=1
    if index==len(QUEUE): return None
    if not repeat_allowed(base,coin_key(index),day): return None
    png,brand=approved_artwork(base,index)
    return dict(coin_key=coin_key(index),brand=brand,caption=caption(index,day,platform='linkedin')),png,None

def linkedin_caption(series,audit,context,now):
    from campaign_hashtags import apply_hashtags
    ticker=None
    ranked=()
    if series=='daily-rates':
        from market_context import market_caption, select_focus
        text=market_caption(context,now)
        text=text.replace(select_cta(now.date(),'telegram',series),select_cta(now.date(),'facebook',series),1)
        ticker=select_focus(context['coins'])
    elif series=='why-swap':
        from why_swap import QUEUE, coin_key
        from buffer_linkedin.why_swap_caption import linkedin_why_swap
        ticker=ticker_from_key(audit['coin_key'])
        index=next(i for i in range(len(QUEUE)) if coin_key(i)==audit['coin_key'])
        text=linkedin_why_swap(ticker,QUEUE[index][1],now.date())
    else:
        text=audit['caption']
        ranked=tuple(c['symbol'] for c in audit['coins'])
    # Use the exact mapped campaign destination; plain LinkedIn captions cannot hide links.
    text=retag(text.strip(),'linkedin',series,now.date(),ticker if series=='why-swap' else None)
    return apply_hashtags(text,series,ticker=ticker,ranked_assets=ranked,platform='linkedin',day=now.date())


def prepare(series,now):
    day=now.date().isoformat()
    folder=ROOT/f'docs/{series}/linkedin-sources/{day}/{os.environ["GITHUB_RUN_ID"]}-{os.environ.get("GITHUB_RUN_ATTEMPT","1")}'
    folder.mkdir(parents=True,exist_ok=False)
    result={'daily-rates':daily,'why-swap':why_source,'weekly-gainers':weekly}[series](now,folder)
    if result is None: return None
    audit,png,context=result
    digest=hashlib.sha256(png).hexdigest()
    if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png)>10_000_000: raise Block('Invalid PNG')
    audit.update(status='VALIDATED',date_sast=day,mode='INDEPENDENT_LINKEDIN',image_sha256=digest,caption=linkedin_caption(series,audit,context,now))
    path=folder/(day+'.json')
    image=folder/(day+'.png')
    image.write_bytes(png)
    path.write_text(json.dumps(audit,ensure_ascii=False,indent=2)+'\n')
    git('add','-f','--',str(path.relative_to(ROOT)),str(image.relative_to(ROOT)))
    git('commit','-m','Validate LinkedIn '+series+' '+day)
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
        if stamp.utcoffset() is None or url.scheme!='https' or url.netloc not in ('www.linkedin.com','linkedin.com') or not url.path.startswith(('/posts/','/feed/update/','/company/')):
            raise Block('LinkedIn permalink or timestamp invalid')
        record.update(status='PUBLISHED',verification='BUFFER_AUTOMATIC_SENT_READBACK',published_at_sast=stamp.astimezone(SAST).isoformat(timespec='seconds'),public_url=link)
    elif state=='error': record['status']='FAILED'
    elif state in ('scheduled','sending'): record['status']='ACCEPTED'
    else: raise Block('Unexpected LinkedIn delivery state')

def publish(series,now,api,channel,prepared,*,authorized_test_date=None):
    if holiday(now): raise Block('holiday blackout')
    day=now.date().isoformat()
    output=ROOT/f'docs/{series}/linkedin-publications/{day}.json'
    tag=f'coinoswap-linkedin-buffer-{series}-{day}'
    if output.exists() or read_tag(tag): return
    audit,png,sha,path=prepared
    if series=='why-swap' and not repeat_allowed(ROOT/'docs/why-swap',audit['coin_key'],day): raise Block('Why Swap repeat cooldown')
    caption=audit['caption']
    if not caption or len(caption)>3000: raise Block('LinkedIn caption length invalid')
    posts=api.posts(channel,statuses=['scheduled','sending','sent','draft','needs_approval'],since=(now-timedelta(days=1)).isoformat())
    posts=[p for p in posts if not (p.get('status')=='draft' and p.get('text','').startswith('PRIVATE LINKEDIN FORMAT CHECK'))]
    if duplicate(posts,caption,series,day): raise Block('Matching LinkedIn post exists')
    if len(api.posts(channel,statuses=['scheduled','sending']))>=10: raise Block('Buffer queue full')
    jpeg=jpeg_derivative(png)
    asset=api.upload(channel,jpeg,f'coinoswap-linkedin-{series}-{day}.jpg')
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
    record=dict(status='ACCEPTED',platform='linkedin',provider='Buffer',post_name=NAMES[series],campaign_key=series.replace('-','_') if series!='weekly-gainers' else 'weekly_gainers',date_sast=day,buffer_post_id=post['id'],buffer_asset_id=asset,channel_id=CHANNEL_ID,organization_id=ORG_ID,caption=caption,source_commit=sha,source_audit_path=path,source_image_sha256=audit['image_sha256'],derivative_sha256=hashlib.sha256(jpeg).hexdigest(),reservation_tag=tag,github_run_id=os.environ.get('GITHUB_RUN_ID'),mode='MANUAL_LIVE_TEST' if authorized_test_date else 'INDEPENDENT_LINKEDIN',created_at_sast=now.isoformat())
    if audit.get('coin_key'): record['coin_key']=audit['coin_key']
    persist(output,record)
    for _ in range(5):
        promote(record,api.post(post['id']),channel)
        persist(output,record)
        if record['status']=='PUBLISHED': return
        if record['status']=='FAILED': raise Block('LinkedIn delivery failed; reservation retained')
        sleep(5)
    raise Block('LinkedIn accepted but not yet confirmed; do not resend')

def main():
    now=datetime.now(SAST)
    day=now.date().isoformat()
    failed=False
    for series in due_series(now):
        try:
            if (ROOT/f'docs/{series}/linkedin-publications/{day}.json').exists(): continue
            if read_tag(f'coinoswap-linkedin-buffer-{series}-{day}'): raise Block('Reserved without receipt; inspect Buffer')
            api=LinkedIn()
            channel=api.target()
            proof=json.loads((ROOT/'docs/linkedin/draft-check.json').read_text())
            if proof.get('status')!='PRIVATE_DRAFT_VERIFIED' or proof.get('channel_id')!=CHANNEL_ID: raise Block('Private draft proof required')
            prepared=prepare(series,datetime.now(SAST))
            if prepared is not None: publish(series,datetime.now(SAST),api,channel,prepared)
        except Exception as exc:
            failed=True
            print('::error::'+series+': '+(str(exc) if isinstance(exc,Block) else type(exc).__name__))
    if failed: sys.exit(1)

if __name__=='__main__': main()
