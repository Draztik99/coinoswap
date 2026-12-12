import sys,unittest
from unittest.mock import patch
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'social-publisher'),str(ROOT/'social-publisher/live')]
from campaign_urls import campaign_url,direct_campaign_url,retag,PLATFORMS,SERIES,tracker_config
from why_swap import QUEUE,caption
class CampaignURLs(unittest.TestCase):
    @patch('campaign_urls.tracker_config',return_value={})
    def test_all_assets_all_platforms(self,_):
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
    @patch('campaign_urls.tracker_config',return_value={})
    def test_generic_and_legacy(self,_):
        for p in PLATFORMS:
            for s in ('daily-rates','weekly-gainers'):
                q=parse_qs(urlsplit(campaign_url(p,s,'2026-12-11')).query)
                self.assertEqual(q['utm_source'],[p])
                self.assertNotIn('amount',q)
        self.assertIn('👉 https://www.coinoswap.com/\n',caption(0,'2026-12-11',format_version=4))

    def test_tracker_activation_and_safe_fallback(self):
        origin="https://coinoswap-link-tracker.example.workers.dev"
        with patch("campaign_urls.tracker_config",return_value={"origin":origin,"platforms":["telegram","linkedin","x"]}):
            url=campaign_url("telegram","why-swap","2026-12-11","GRAM")
            self.assertEqual(url,origin+"/r/telegram/why-swap/2026-12-11/gram")
            self.assertEqual(campaign_url("facebook","daily-rates","2026-12-11"),direct_campaign_url("facebook","daily-rates","2026-12-11"))
            self.assertEqual(retag(url,"linkedin","why-swap","2026-12-11","GRAM"),origin+"/r/linkedin/why-swap/2026-12-11/gram")
        with patch("campaign_urls.tracker_config",return_value={"origin":"https://evil.test","platforms":["x"]}):
            self.assertEqual(campaign_url("x","daily-rates","2026-12-11"),direct_campaign_url("x","daily-rates","2026-12-11"))

    def test_production_tracker_routes_remain_disabled(self):
        self.assertEqual(tracker_config().get('platforms'),[])
        for platform in PLATFORMS:
            for series in SERIES:
                ticker=QUEUE[0][0] if series=='why-swap' else None
                self.assertEqual(campaign_url(platform,series,'2026-12-11',ticker),
                                 direct_campaign_url(platform,series,'2026-12-11',ticker))
