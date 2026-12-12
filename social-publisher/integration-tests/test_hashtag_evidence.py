"""Offline evidence ranking and safe fallback tests."""
import sys
import unittest
import tempfile
import json
from pathlib import Path
from datetime import date, timedelta

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from campaign_hashtags import campaign_hashtags, apply_hashtags, load_evidence, market_signal, google_trends_signal
from hashtag_market_refresh import snapshot
from google_trends_refresh import parse_feed, snapshot as trends_snapshot, feed_url, MARKETS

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

    def test_google_trends_search_signal_is_separate_and_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            record=trends_snapshot({'US':{'status':'ok','feed':feed_url('US'),'crypto_related':[
                {'query':'Stellar XLM cross-border payments','approx_searches':'20K+','published_at':'Wed, 17 Dec 2026 10:00:00 GMT','query_rank':1,
                 'asset_matches':['XLM'],'topic_tags':['CrossBorderPayments','CryptoMarket']}]},
                'GB':{'status':'unavailable','feed':feed_url('GB'),'crypto_related':[]}},'2026-12-17')
            (root/'2026-12-17.json').write_text(json.dumps(record))
            scores=google_trends_signal(DAY,root)
            self.assertEqual(set(scores),{'CrossBorderPayments','CryptoMarket'})
            self.assertEqual(scores['CrossBorderPayments'],1.0)
            self.assertFalse(google_trends_signal(DAY+timedelta(days=3),root))
    def test_google_trends_only_adds_socially_supported_tags(self):
        rows=[sample('CrossBorderPayments',n=4),sample('CryptoPayments',n=4)]
        with_tag=campaign_hashtags('why-swap',ticker='XLM',platform='telegram',day=DAY,
                                   evidence=rows,market=set(),google_trends={'CryptoPayments'})
        self.assertEqual(with_tag,'#XLM #CryptoPayments #CrossBorderPayments')
        self.assertNotIn('#ETH',with_tag)
        self.assertEqual(campaign_hashtags('why-swap',ticker='XLM',platform='telegram',day=DAY,
                                           evidence=[],market=set(),google_trends={'ETH','Ethereum'}),'#XLM')
    def test_rss_parser_filters_unrelated_and_competing_asset_queries(self):
        feed=b'''<?xml version="1.0"?><rss xmlns:ht="https://trends.google.com/trending/rss"><channel>
          <item><title>Stellar XLM crypto cross-border payments</title><ht:approx_traffic>20K+</ht:approx_traffic><pubDate>Wed, 17 Dec 2026 10:00:00 GMT</pubDate></item>
          <item><title>Ethereum price today</title><ht:approx_traffic>50K+</ht:approx_traffic></item>
          <item><title>Celebrity news</title><ht:approx_traffic>100K+</ht:approx_traffic></item>
        </channel></rss>'''
        result=parse_feed(feed,'US')
        self.assertEqual([row['query'] for row in result],['Stellar XLM crypto cross-border payments','Ethereum price today'])
        self.assertEqual(result[0]['asset_matches'],['XLM'])
        self.assertEqual(result[0]['query_rank'],1)
        self.assertIn('CrossBorderPayments',result[0]['topic_tags'])
        self.assertEqual(result[1]['asset_matches'],['ETH'])
        self.assertNotIn('Ethereum',result[0]['topic_tags'])
        self.assertEqual(len(MARKETS),12)
        self.assertEqual(parse_feed(b'<rss><channel><item><title>Stellar alignment</title></item></channel></rss>','US'),[])
        with self.assertRaises(ValueError):
            parse_feed(b'<!DOCTYPE rss [<!ENTITY e "boom">]><rss/>','US')
    def test_google_trends_score_uses_rank_and_market_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            record=trends_snapshot({
                'US':{'status':'ok','feed':feed_url('US'),'crypto_related':[
                    {'query':'Crypto market','query_rank':1,'topic_tags':['CryptoMarket']},
                    {'query':'Smart contract blockchain','query_rank':10,'topic_tags':['SmartContracts']}]},
                'GB':{'status':'ok','feed':feed_url('GB'),'crypto_related':[
                    {'query':'Crypto market','query_rank':3,'topic_tags':['CryptoMarket']}]},
                'ZA':{'status':'unavailable','feed':feed_url('ZA'),'crypto_related':[]}},'2026-12-17')
            (root/'2026-12-17.json').write_text(json.dumps(record))
            scores=google_trends_signal(DAY,root)
            self.assertGreater(scores['CryptoMarket'],scores['SmartContracts'])
    def test_google_trends_snapshot_requires_successful_market(self):
        with self.assertRaises(ValueError):
            trends_snapshot({'ZA':{'status':'unavailable','feed':feed_url('ZA'),'crypto_related':[]}},'2026-12-17')
    def test_legacy_tag_removal(self):
        text=apply_hashtags('Why swap $XLM?\n\n#ETH #BTC', 'why-swap',ticker='XLM',day=DAY,evidence=[])
        self.assertEqual(text,'Why swap $XLM?\n\n#XLM')
