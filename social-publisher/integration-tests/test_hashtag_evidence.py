"""Offline evidence ranking and safe fallback tests."""
import sys
import unittest
import tempfile
import json
from pathlib import Path
from datetime import date, timedelta

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from campaign_hashtags import campaign_hashtags, apply_hashtags, load_evidence, market_signal, google_trends_signal, broad_hashtag_decision, BROAD_START
from hashtag_market_refresh import snapshot
from google_trends_refresh import scan_feed, classify_query, collect_market, parse_feed, snapshot as trends_snapshot, feed_url, MARKETS

DAY=date(2026,12,18)
def sample(tag='CrossBorderPayments', platform='telegram', asset='XLM', n=5):
    return dict(tag=tag, platform=platform, campaign='why-swap', asset=asset, method='public_post_sample',
        posts=[dict(url=f'https://t.me/channel{i}/{i+10}',account=f'channel{i}',
                    published_on=(DAY-timedelta(days=i+1)).isoformat(),relevant=True,spam=False) for i in range(n)])

class EvidenceTests(unittest.TestCase):
    def test_fallback_not_padding(self):
        self.assertEqual(campaign_hashtags('why-swap',ticker='XLM',platform='telegram',day=DAY,evidence=[],market={'CryptoPayments'}) ,'#XLM #Stellar #CrossBorderPayments #CryptoPayments')
        self.assertEqual(campaign_hashtags('daily-rates',day=BROAD_START,evidence=[],market=set(),google_trends={}),'#CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap')
        self.assertEqual(campaign_hashtags('weekly-gainers',ranked_assets=('XLM','ETH','KAS','SOL','BTC','XMR')),'#XLM #ETH #KAS #SOL #BTC')
    def test_rank_only_eligible_platform_and_asset(self):
        rows=[sample(),sample('CryptoPayments',n=3),sample('Stellar',asset='ETH'),sample('ETH')]
        tags=campaign_hashtags('why-swap',ticker='XLM',platform='telegram',day=DAY,evidence=rows,market=set())
        self.assertEqual(tags,'#XLM #CrossBorderPayments #CryptoPayments #Stellar')
        self.assertEqual(campaign_hashtags('why-swap',ticker='XLM',platform='instagram',day=DAY,evidence=rows) ,'#XLM #Stellar #CrossBorderPayments #CryptoPayments')
    def test_spam_and_duplicate_do_not_qualify(self):
        row=sample()
        row['posts'][0]['spam']=True
        row['posts'][1]['spam']=True
        other=sample('CryptoPayments')
        other['posts']=[other['posts'][0]]*10
        self.assertEqual(campaign_hashtags('why-swap',ticker='XLM',platform='telegram',day=DAY,evidence=[row,other]) ,'#XLM #Stellar #CrossBorderPayments #CryptoPayments')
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
        self.assertEqual(with_tag,'#XLM #CryptoPayments #CrossBorderPayments #Stellar')
        self.assertNotIn('#ETH',with_tag)
        self.assertEqual(campaign_hashtags('why-swap',ticker='XLM',platform='telegram',day=DAY,
                                           evidence=[],market=set(),google_trends={'ETH','Ethereum'}) ,'#XLM #Stellar #CrossBorderPayments #CryptoPayments')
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
        self.assertEqual(text,'Why swap $XLM?\n\n#XLM #Stellar #CrossBorderPayments #CryptoPayments')

class BroadHashtagsTests(unittest.TestCase):
    def test_only_recurring_broad_posts_explore(self):
        for i in range(12):
            d=BROAD_START+timedelta(days=i)
            signals={'Crypto','CryptoPrices','MarketUpdate','ETH','Solana','YieldFarming'}
            self.assertEqual(campaign_hashtags('why-swap',ticker='XLM',platform='telegram',day=d,evidence=[],market=signals,google_trends=signals) ,'#XLM #Stellar #CrossBorderPayments #CryptoPayments')
            self.assertEqual(campaign_hashtags('daily-rates',ticker='XMR',platform='telegram',day=d,evidence=[],market=signals,google_trends=signals) ,'#XMR #Monero #Privacy #DigitalCash')
            self.assertEqual(campaign_hashtags('weekly-gainers',ranked_assets=['BTC','ETH'],platform='telegram',day=d,evidence=[],market=signals,google_trends=signals),'#BTC #ETH')
            self.assertEqual(campaign_hashtags('daily-rates',platform='x',day=d,evidence=[],market=signals,google_trends=signals),'#CoinoSwap')

    def test_baseline_and_rotating_trials_with_no_data(self):
        got=[broad_hashtag_decision('facebook',BROAD_START+timedelta(days=i),[],set(),{}) for i in range(12)]
        self.assertEqual([got[i] for i in (0,4,8)],[(None,'baseline')]*3)
        self.assertEqual([got[i][0] for i in (1,5,9)],['Crypto','CryptoPrices','MarketUpdate'])
        self.assertTrue(all(got[i][1]=='contextual_trial' for i in (1,5,9)))
        self.assertEqual(got[2],(None,'baseline'))

    def test_search_signals_can_suggest_broad_tags_without_social_samples(self):
        d=BROAD_START+timedelta(days=2)
        self.assertEqual(broad_hashtag_decision('facebook',d,[],{'Crypto'},{}),('Crypto','coingecko_market_interest'))
        self.assertEqual(broad_hashtag_decision('facebook',d,[],set(),{'CryptoPrices':.9}),('CryptoPrices','google_search_interest'))
        self.assertEqual(broad_hashtag_decision('facebook',d,[],{'ETH','YieldFarming'},{'Bitcoin':1,'AI':1}),(None,'baseline'))
        self.assertEqual(campaign_hashtags('daily-rates',day=d,evidence=[],market={'Crypto'},google_trends={'CryptoPrices':1}),'#CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap #CryptoPrices')

    def test_coingecko_covered_coin_can_suggest_crypto_not_asset_hashtag(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            record=snapshot({'coins':[{'item':{'id':'bitcoin','name':'Bitcoin','symbol':'BTC'}}],'categories':[{'name':'Yield Farming'}]},'2026-12-17')
            (root/'2026-12-17.json').write_text(json.dumps(record))
            self.assertEqual(market_signal(DAY,root),{'Crypto'})
            self.assertFalse(market_signal(DAY+timedelta(days=3),root))


class ExpandedGoogleTrendsTests(unittest.TestCase):
    def test_scan_beyond_twenty_and_record_coverage(self):
        titles = ['Unrelated sports event '+str(i) for i in range(35)]
        titles += ['Bitcoin price today','Crypto market update','Bitcoin price today','Celebrity news']
        feed = ('<rss><channel>'+''.join('<item><title>'+t+'</title></item>' for t in titles)+'</channel></rss>').encode()
        rows, stats = scan_feed(feed,'US')
        self.assertEqual([r['query_rank'] for r in rows],[36,37])
        self.assertEqual(stats,dict(feed_entries=39,examined=39,matched=2,rejected=36,duplicates=1,scan_truncated=False,matches_truncated=False))
        self.assertIn('CryptoPrices',rows[0]['topic_tags'])
        self.assertIn('MarketUpdate',rows[1]['topic_tags'])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            rec=trends_snapshot({'US':dict(status='ok',feed=feed_url('US'),crypto_related=rows,coverage=stats)},'2026-12-17')
            (root/'2026-12-17.json').write_text(json.dumps(rec))
            scores=google_trends_signal(DAY,root)
            self.assertGreater(scores['CryptoPrices'],0)
            self.assertGreater(scores['MarketUpdate'],0)
            self.assertEqual(broad_hashtag_decision('facebook',BROAD_START+timedelta(days=2),[],set(),{'CryptoPrices':scores['CryptoPrices']})[0],'CryptoPrices')

    def test_multilingual_and_ambiguous_terms(self):
        for query in ('Bitcoin Kurs heute','prix bitcoin','preço bitcoin','criptomonedas precios','crypto prices','比特币价格','बिटकॉइन की कीमत'):
            self.assertIn('CryptoPrices',classify_query(query)[1],query)
        for query in ('Stellar alignment','Tron movie','ETH Zurich','gold price','near the market','Tether a horse','market update','gram flour price'):
            self.assertEqual(classify_query(query),((),()),query)
        self.assertIn('Crypto',classify_query('cryptomonnaies')[1])
        self.assertIn('MarketUpdate',classify_query('mercado de criptomoedas notícias')[1])

    def test_limits_and_empty_feeds(self):
        feed=('<rss><channel>'+''.join('<item><title>Bitcoin price '+str(i)+'</title></item>' for i in range(505))+'</channel></rss>').encode()
        rows, stats=scan_feed(feed,'US')
        self.assertEqual(stats['examined'],500)
        self.assertEqual(stats['matched'],500)
        self.assertEqual(len(rows),50)
        self.assertTrue(stats['scan_truncated'])
        self.assertTrue(stats['matches_truncated'])
        with self.assertRaises(ValueError):
            scan_feed(b'<rss><channel/></rss>','US')

    def test_quiet_feed_distinct_from_empty(self):
        rows, stats = scan_feed(b'<rss><channel><item><title>Celebrity news</title></item></channel></rss>','GB')
        self.assertEqual(rows,[])
        self.assertEqual(stats['examined'],1)
        self.assertEqual(stats['rejected'],1)

    def test_intraday_samples_merge_without_duplicate_inflation(self):
        import tempfile, json
        from pathlib import Path
        from datetime import date
        from campaign_hashtags import google_trends_signal
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            directory=root/'intraday'/'2026-12-12'
            directory.mkdir(parents=True)
            def sample(hour, tag, rank):
                obj=dict(schema=1,source='https://trends.google.com/trending/rss',
                         observed_on='2026-12-12',slot_sast=hour,
                         collected_at_sast=f'2026-12-12T{hour}:23:00+02:00',
                         markets={'US':dict(status='ok',coverage={'examined':10},
                             crypto_related=[dict(query='crypto prices',query_rank=rank,topic_tags=[tag])])})
                (directory/(hour+'.json')).write_text(json.dumps(obj))
            sample('08','CryptoPrices',2)
            sample('10','CryptoPrices',2)
            sample('12','MarketUpdate',4)
            signals=google_trends_signal(date(2026,12,13),root)
            self.assertAlmostEqual(signals['CryptoPrices'],.95)
            self.assertAlmostEqual(signals['MarketUpdate'],.85)
            self.assertFalse(google_trends_signal(date(2026,12,12),root))
            self.assertFalse(google_trends_signal(date(2026,12,15),root))
