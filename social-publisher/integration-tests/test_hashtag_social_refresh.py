"""No-network checks for the daily evidence job and the real selector."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from campaign_hashtags import campaign_hashtags, load_evidence, own_performance
from hashtag_social_refresh import build, refresh

NOW = datetime.fromisoformat('2026-12-12T17:00:00+02:00')
DAY = NOW.date() + timedelta(days=1)


class SocialRefreshTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def save(self, name, obj):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj))
        return path

    def review(self, accounts=('news1', 'news2', 'news3')):
        posts = [dict(account=a, url=f'https://t.me/{a}/{index+10}',
                      published_on='2026-12-11', relevant=True, spam=False)
                 for index, a in enumerate(accounts)]
        row = dict(platform='telegram', campaign='daily-rates', asset='', tag='Crypto', posts=posts)
        return self.save('hashtag-reviews/2026-12-12.json', dict(schema=1, observed_on='2026-12-12',
                         method='public_post_sample', records=[row]))

    def measurement(self, number, hours=24, count=2, pid=None):
        posted = NOW - timedelta(days=number+1, hours=6)
        stamp = posted.isoformat()
        url = f'https://t.me/coinoswap/{number+1}'
        caption = '• Bitcoin: BTC up\n• Ethereum: ETH up\n• Monero: XMR up\n\n#CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap' + (' #Crypto' if number < 3 else '')
        self.save(f'daily-rates/telegram-publications/{posted.date()}.json',
                  dict(platform='telegram', status='PUBLISHED', verification='TELEGRAM_SEND_RESPONSE',
                       public_url=url, provider_post_id=number+1, published_at_sast=stamp,
                       date_sast=str(posted.date()), telegram_caption_html=caption))
        self.save(f'social-analytics/snapshots/telegram/{number+1}/{hours}.json',
                  dict(platform='telegram', campaign_key='daily_rates', public_url=url,
                       provider_post_id=pid or str(number+1), published_at_sast=stamp,
                       collected_at_sast=(posted+timedelta(hours=hours)).isoformat(),
                       metrics=dict(views=10, reactions=count)))

    def test_receipt_and_snapshot_join_and_minimum_comparison(self):
        self.review()
        for i in range(6):
            self.measurement(i, count=4 if i < 3 else 1)
        self.measurement(0, 21, 10)
        refresh(self.root, NOW)
        folder = self.root / 'hashtag-evidence'
        self.assertFalse(load_evidence(NOW.date(), folder))
        rows = load_evidence(DAY, folder)
        self.assertEqual(len(rows[0]['performance']), 6)
        self.assertAlmostEqual(own_performance(rows[0], 'telegram', DAY), .875)
        rows[0]['performance'].pop()
        self.assertIsNone(own_performance(rows[0], 'telegram', DAY))
        self.assertEqual(campaign_hashtags('daily-rates', platform='telegram', day=DAY,
                                          evidence=rows,market=set(),google_trends={}), '#CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap #Crypto')
        self.assertEqual(campaign_hashtags('daily-rates', platform='instagram', day=DAY,
                                          evidence=rows,market=set(),google_trends={}), '#CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap #Crypto')

    def test_missing_or_wrong_measurements_never_count(self):
        self.measurement(0, 19)
        self.measurement(1, 29)
        self.measurement(2, pid='999')
        self.measurement(3, count=None)
        self.measurement(4, count=True)
        self.assertEqual(build(self.root, NOW)['owned_posts'], [])
        self.measurement(5)
        self.assertTrue(all(r['method']=='owned_broad_performance' for r in build(self.root, NOW)['records']))

    def test_aliases_owned_and_future_posts_do_not_unlock_tags(self):
        path = self.review(('news1', 'news2', 'coinoswap'))
        data = json.loads(path.read_text())
        posts = data['records'][0]['posts']
        posts.extend([dict(posts[0], url='https://t.me/s/news1/10'),
                      dict(posts[0], url='https://t.me/news3/11', account='news3',
                           published_on='2026-12-13')])
        self.save(path, data)
        rows = build(self.root, NOW)['records']
        self.assertEqual(len(rows[0]['posts']), 2)
        self.assertEqual(campaign_hashtags('daily-rates', platform='telegram', day=DAY,
                                          evidence=rows,market=set(),google_trends={}), '#CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap')

    def test_rerun_does_not_rewrite_or_renew_a_review(self):
        self.review()
        refresh(self.root, NOW)
        path = self.root / 'hashtag-evidence' / f'{DAY}.json'
        original = path.read_bytes()
        self.measurement(0)
        refresh(self.root, NOW)
        self.assertEqual(original, path.read_bytes())
        aged = build(self.root, NOW + timedelta(days=14))['records']
        self.assertTrue(all(r['method']=='owned_broad_performance' and not r['posts'] for r in aged))
        self.assertTrue(all(own_performance(r, r['platform'], DAY+timedelta(days=14)) is None for r in aged))
        self.assertFalse(build(self.root, NOW - timedelta(days=1))['records'])

    def test_actual_first_sample_scope_and_expiration(self):
        folder = Path(__file__).resolve().parents[2] / 'docs' / 'hashtag-evidence'
        rows = load_evidence(DAY, folder)
        self.assertEqual(campaign_hashtags('daily-rates', platform='linkedin', day=DAY,
                                          evidence=rows,market=set(),google_trends={}), '#CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap #Crypto')
        for platform in ('facebook', 'telegram'):
            self.assertEqual(campaign_hashtags('daily-rates', platform=platform, day=DAY,
                                              evidence=rows,market=set(),google_trends={}), '#CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap')
        self.assertEqual(campaign_hashtags('daily-rates', platform='instagram', day=DAY,
                                          evidence=rows,market=set(),google_trends={}), '#CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap #Crypto')
        self.assertEqual(campaign_hashtags('why-swap', platform='linkedin', ticker='XLM',
                                          day=DAY, evidence=rows,market=set(),google_trends={}), '#XLM #Stellar #CrossBorderPayments #CryptoPayments')
        self.assertEqual(campaign_hashtags('daily-rates', platform='linkedin',
                                          day=DAY + timedelta(days=3), evidence=rows,market=set(),google_trends={}), '#CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap')

    def test_focused_daily_posts_are_not_used_for_broad_learning(self):
        self.measurement(0)
        receipt=next((self.root/'daily-rates/telegram-publications').glob('*.json'))
        row=json.loads(receipt.read_text())
        row['telegram_caption_html']='Monero in focus\n• Daily move: XMR up\n#CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap #Crypto'
        receipt.write_text(json.dumps(row))
        result=build(self.root,NOW)
        self.assertFalse(result['owned_posts'][0]['broad'])
        self.assertFalse(result['records'])
