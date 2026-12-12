"""Offline evidence ranking and safe fallback tests."""
import sys
import unittest
import tempfile
import json
from pathlib import Path
from datetime import date, timedelta

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from campaign_hashtags import campaign_hashtags, apply_hashtags, load_evidence, market_signal
from hashtag_market_refresh import snapshot

DAY=date(2026,12,18)
def sample(tag='CrossBorderPayments', platform='telegram', asset='XLM', n=5):
    return dict(tag=tag, platform=platform, campaign='why-swap', asset=asset, method='public_post_sample',
        posts=[dict(url=f'https://t.me/channel{i}/{i+10}',account=f'channel{i}',
                    published_on=(DAY-timedelta(days=i+1)).isoformat(),relevant=True,spam=False) for i in range(n)])

class EvidenceTests(unittest.TestCase):
    def test_fallback_not_padding(self):
        self.assertEqual(campaign_hashtags('why-swap',ticker='XLM',platform='telegram',day=DAY,evidence=[],market={'CryptoPayments'}),'#XLM')
        self.assertEqual(campaign_hashtags('daily-rates',day=DAY,evidence=[]),'#CryptoMarket')
        self.assertEqual(campaign_hashtags('weekly-gainers',ranked_assets=('XLM','ETH','KAS','SOL','BTC','XMR')),'#XLM #ETH #KAS #SOL #BTC')
    def test_rank_only_eligible_platform_and_asset(self):
        rows=[sample(),sample('CryptoPayments',n=3),sample('Stellar',asset='ETH'),sample('ETH')]
        tags=campaign_hashtags('why-swap',ticker='XLM',platform='telegram',day=DAY,evidence=rows,market=set())
        self.assertEqual(tags,'#XLM #CrossBorderPayments #CryptoPayments')
        self.assertEqual(campaign_hashtags('why-swap',ticker='XLM',platform='instagram',day=DAY,evidence=rows),'#XLM')
    def test_spam_and_duplicate_do_not_qualify(self):
        row=sample()
        row['posts'][0]['spam']=True
        row['posts'][1]['spam']=True
        other=sample('CryptoPayments')
        other['posts']=[other['posts'][0]]*10
        self.assertEqual(campaign_hashtags('why-swap',ticker='XLM',platform='telegram',day=DAY,evidence=[row,other]),'#XLM')
    def test_expired_snapshot_and_market_signal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'2026-12-18.json').write_text(json.dumps(dict(schema=1,effective_from='2026-12-18',observed_on='2026-12-17',records=[sample()])))
            self.assertTrue(load_evidence(DAY,root))
            self.assertFalse(load_evidence(DAY+timedelta(days=15),root))
            self.assertFalse(load_evidence(DAY-timedelta(days=1),root))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            record=snapshot({'coins':[{'item':{'id':'stellar','name':'Stellar','symbol':'XLM'}}],'categories':[{'name':'Payment Solutions'}]},'2026-12-17')
            (root/'2026-12-17.json').write_text(json.dumps(record))
            self.assertEqual(market_signal(DAY,root),{'CryptoPayments'})
            self.assertFalse(market_signal(DAY+timedelta(days=3),root))
    def test_legacy_tag_removal(self):
        text=apply_hashtags('Why swap $XLM?\n\n#ETH #BTC', 'why-swap',ticker='XLM',day=DAY,evidence=[])
        self.assertEqual(text,'Why swap $XLM?\n\n#XLM')
