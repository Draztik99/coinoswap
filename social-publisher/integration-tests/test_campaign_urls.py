import sys,unittest
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'social-publisher'),str(ROOT/'social-publisher/live')]
from campaign_urls import campaign_url,PLATFORMS,SERIES
from why_swap import QUEUE,caption
class CampaignURLs(unittest.TestCase):
    def test_all_assets_all_platforms(self):
        for platform in PLATFORMS:
            for i,(ticker,_,_) in enumerate(QUEUE):
                url=campaign_url(platform,'why-swap','2026-12-11',ticker)
                q=parse_qs(urlsplit(url).query)
                self.assertEqual(q['from'],['usdt'])
                self.assertEqual(q['fromNetwork'],['trx'])
                self.assertEqual(q['amount'],['500'])
                self.assertEqual(q['to'],[ticker.lower()])
                self.assertNotEqual((q['from'],q['fromNetwork']),(q['to'],q['toNetwork']))
                self.assertEqual(q['utm_source'],[platform])
                self.assertIn(url,caption(i,'2026-12-11',platform))
    def test_generic_and_legacy(self):
        for p in PLATFORMS:
            for s in ('daily-rates','weekly-gainers'):
                q=parse_qs(urlsplit(campaign_url(p,s,'2026-12-11')).query)
                self.assertEqual(q['utm_source'],[p])
                self.assertNotIn('amount',q)
        self.assertIn('👉 https://www.coinoswap.com/\n',caption(0,'2026-12-11',format_version=4))
