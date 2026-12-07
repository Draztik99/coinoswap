import unittest
from campaign_ref import link,campaign_ref
class RefTests(unittest.TestCase):
    def test_unique_per_platform_campaign_date(self):
        refs={campaign_ref(p,c,'2026-12-08') for p in ('facebook','telegram','linkedin','x') for c in ('daily_rates','why_swap','weekly_gainers')}
        self.assertEqual(len(refs),12)
        self.assertEqual(link('x','why-swap','2026-12-08'),'https://www.coinoswap.com/?ref=cs-x-ws-20261208')
    def test_preserves_swap_query_and_referral(self):
        self.assertIn('from=xmr&ref=cs-x-ws-20261208',link('x','why_swap','2026-12-08','https://www.coinoswap.com/?from=xmr'))
        with self.assertRaises(ValueError):link('x','why_swap','2026-12-08','https://www.coinoswap.com/?ref=partner')
    def test_no_instagram_or_external_domain(self):
        with self.assertRaises(KeyError):link('instagram','why_swap','2026-12-08')
        with self.assertRaises(ValueError):link('x','why_swap','2026-12-08','https://example.com/')
