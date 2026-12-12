"""Owner-authorized, single-date replacement of an explicitly deleted X post.

Keep the old reservation and historical evidence. Never resend after the
replacement reservation exists, even if the provider response is uncertain.
"""
import hashlib
import json
import os
import runpy
import subprocess
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from time import sleep
from urllib.parse import urlsplit

DAY='2026-12-12'
OLD_ID='6b1d4504669944ad5fd4372d'
OLD_NATIVE='2131735507394568209'
OLD_TAG='coinoswap-x-buffer-daily-rates-'+DAY
NEW_TAG=OLD_TAG+'-owner-replacement-1'
CHANNEL='6b158d115ead0a865d347564'
ORG='6b154a0d1b96fdd2e6ef9435'
URL='https://www.coinoswap.com/?utm_source=x&utm_medium=social&utm_campaign=daily_rates&utm_content=daily_rates_20261212'

def native_id(url):
    u=urlsplit(url or '')
    parts=u.path.strip('/').split('/')
    if u.scheme=='https' and u.netloc in ('x.com','www.x.com','twitter.com','www.twitter.com') and len(parts)==3 and parts[:2][0].lower()=='coinoswap' and parts[1]=='status' and parts[2].isdigit():
        return parts[2]

def check_original(r):
    if not (r.get('status')=='PUBLISHED' and r.get('verification')=='BUFFER_AUTOMATIC_SENT_READBACK'
        and r.get('platform')=='x' and r.get('provider')=='Buffer' and r.get('date_sast')==DAY
        and r.get('campaign_key')=='daily_rates' and r.get('buffer_post_id')==OLD_ID
        and r.get('channel_id')==CHANNEL and r.get('organization_id')==ORG
        and r.get('reservation_tag')==OLD_TAG and native_id(r.get('public_url'))==OLD_NATIVE
        and 'workers.dev/' in r.get('caption','')):
        raise RuntimeError('Original deleted post receipt mismatch; no replacement attempted')

def without_deleted(posts, old):
    """Exclude only the exact owner-deleted, previously sent record."""
    result=[]
    for p in posts:
        if p.get('id')!=OLD_ID:
            if not (p.get('status')=='draft' and p.get('text','').startswith('PRIVATE X FORMAT CHECK')):
                result.append(p)
            continue
        if (p.get('channelId')!=CHANNEL or p.get('status')!='sent' or p.get('text')!=old['caption']
            or [a.get('id') for a in p.get('assets',[])]!=[old['buffer_asset_id']]
            or (p.get('externalLink') and native_id(p['externalLink'])!=OLD_NATIVE)):
            raise RuntimeError('Deleted post identity or state changed; refusing replacement')
    return result

def check_caption(text):
    links=[s for s in text.split() if s.startswith('https://') or s.startswith('http://')]
    if links!=[URL] or 'workers.dev' in text or text.count('#')>1 or not all('$'+s in text for s in ('BTC','ETH','XMR')):
        raise RuntimeError('Approved direct-domain caption required')

def commit_paths(m,paths,message):
    git=m['git']
    git('add','--',*[str(p.relative_to(m['ROOT'])) for p in paths])
    git('commit','-m',message)
    for i in range(3):
        git('fetch','origin','main')
        git('rebase','origin/main')
        try:
            git('push','origin','HEAD:main')
            return
        except subprocess.CalledProcessError:
            if i==2: raise

def main():
    m=runpy.run_path('social-publisher/buffer_x/publisher.py',run_name='x_replacement')
    now=datetime.now(m['SAST'])
    if now.date().isoformat()!=DAY or m['holiday'](now) or 'daily-rates' not in m['due_series'](now):
        raise RuntimeError('Outside authorized same-day recovery window')
    root=m['ROOT']
    active=root/f'docs/daily-rates/x-publications/{DAY}.json'
    archive=root/f'docs/daily-rates/x-superseded/{DAY}-{OLD_NATIVE}.json'
    if archive.exists() or m['read_tag'](NEW_TAG) or not m['read_tag'](OLD_TAG):
        raise RuntimeError('Replacement already attempted or original reservation missing; no resend')
    old=json.loads(active.read_text())
    check_original(old)
    if m['campaign_url']('x','daily-rates',now.date())!=URL:
        raise RuntimeError('Direct CoinoSwap URL not configured; no post attempted')
    api=m['XChannel']()
    channel=api.target()
    proof=json.loads((root/'docs/x/draft-check.json').read_text())
    if proof.get('status')!='PRIVATE_DRAFT_VERIFIED' or proof.get('channel_id')!=CHANNEL:
        raise RuntimeError('Verified private draft proof required')
    def scan(caption):
        posts=without_deleted(api.posts(channel,statuses=['scheduled','sending','sent','draft','needs_approval'],since=(datetime.now(m['SAST'])-timedelta(days=1)).isoformat()),old)
        if m['duplicate'](posts,caption,'daily-rates',DAY) or any(
            (p.get('sentAt') or p.get('dueAt') or p.get('createdAt'))
            and datetime.fromisoformat((p.get('sentAt') or p.get('dueAt') or p.get('createdAt')).replace('Z','+00:00')).astimezone(m['SAST']).date().isoformat()==DAY
            and __import__('re').search(r'crypto price check|daily\s+(?:rates|prices)',p.get('text') or '',__import__('re').I)
            for p in posts):
            raise RuntimeError('Another matching X post exists; no resend')
    scan(old['caption'])
    # Archive exactly the prior verified receipt outside the active receipt
    # catalogue. Keep all original analytics snapshots and both Git reservations.
    m['persist'](archive,dict(old,owner_confirmed_deleted=True,archive_reason='Owner deleted post because public Worker link looked suspicious',archived_at_sast=now.isoformat()))
    active.unlink()
    commit_paths(m,[active,archive],'Archive owner-deleted X Daily Rates receipt '+DAY)
    prepared=m['prepare']('daily-rates',datetime.now(m['SAST']))
    if prepared is None: raise RuntimeError('No fresh source')
    audit,png,sha,path=prepared
    caption=audit['caption']
    check_caption(caption)
    if m['weighted_length'](caption)>280: raise RuntimeError('Caption too long')
    scan(caption)
    if len(api.posts(channel,statuses=['scheduled','sending']))>=10:
        raise RuntimeError('Buffer queue full')
    jpeg=m['jpeg_derivative'](png)
    asset=api.upload(channel,jpeg,'coinoswap-x-daily-rates-replacement-'+DAY+'.jpg')
    api.asset(channel,asset)
    now=datetime.now(m['SAST'])
    m['verify_fresh']('daily-rates',audit,now)
    if now.date().isoformat()!=DAY or 'daily-rates' not in m['due_series'](now) or active.exists():
        raise RuntimeError('Replacement window closed or receipt exists')
    m['TagReservation'](root)._reserve_tag(NEW_TAG,request_id=None)
    post=api.create(channel,caption,asset)
    record=dict(status='ACCEPTED',platform='x',provider='Buffer',post_name='Daily Prices',campaign_key='daily_rates',
        date_sast=DAY,buffer_post_id=post['id'],buffer_asset_id=asset,channel_id=CHANNEL,organization_id=ORG,
        caption=caption,source_commit=sha,source_audit_path=path,source_image_sha256=audit['image_sha256'],
        derivative_sha256=hashlib.sha256(jpeg).hexdigest(),reservation_tag=NEW_TAG,github_run_id=os.environ.get('GITHUB_RUN_ID'),
        mode='INDEPENDENT_X',created_at_sast=now.isoformat(),replaces_buffer_post_id=OLD_ID,replaces_native_post_id=OLD_NATIVE)
    m['persist'](active,record)
    try:
        for _ in range(5):
            m['promote'](record,api.post(post['id']),channel)
            if record.get('status')=='PUBLISHED' and native_id(record.get('public_url')) in (None,OLD_NATIVE):
                raise RuntimeError('Replacement permalink not distinct')
            m['persist'](active,record)
            if record['status']=='PUBLISHED':
                print('Verified replacement: '+record['public_url'])
                return
            if record['status']=='FAILED': raise RuntimeError('Replacement failed; reservation retained')
            sleep(5)
        raise RuntimeError('Replacement accepted but not confirmed; do not resend')
    finally:
        commit_paths(m,[active],'Record X Daily Rates replacement status '+DAY)

class SafetyTests(unittest.TestCase):
    def test_owner_deleted_exact_identity_only(self):
        old=dict(status='PUBLISHED',verification='BUFFER_AUTOMATIC_SENT_READBACK',platform='x',provider='Buffer',date_sast=DAY,campaign_key='daily_rates',buffer_post_id=OLD_ID,channel_id=CHANNEL,organization_id=ORG,reservation_tag=OLD_TAG,public_url='https://x.com/CoinoSwap/status/'+OLD_NATIVE,caption='https://example.workers.dev/r/x',buffer_asset_id='old-asset')
        check_original(old)
        sent=dict(id=OLD_ID,channelId=CHANNEL,status='sent',text=old['caption'],assets=[{'id':'old-asset'}],externalLink=old['public_url'])
        other=dict(sent,id='different-post')
        self.assertEqual(without_deleted([sent,other],old),[other])
        with self.assertRaises(RuntimeError): without_deleted([dict(sent,status='scheduled')],old)
        with self.assertRaises(RuntimeError): check_original(dict(old,buffer_post_id='different'))
        with self.assertRaises(RuntimeError): check_original(dict(old,date_sast='2026-12-13'))
    def test_direct_caption(self):
        check_caption('$BTC $ETH $XMR\n\n'+URL+'\n\n#CoinoSwap')
        with self.assertRaises(RuntimeError): check_caption('$BTC $ETH $XMR\n\nhttps://example.workers.dev/r/x')
        with self.assertRaises(RuntimeError): check_caption('$BTC $ETH $XMR\n\n'+URL+' #CoinoSwap #BTC')

if __name__=='__main__':
    import sys
    if sys.argv[1:]==['--test']: unittest.main(argv=[sys.argv[0]])
    else: main()
