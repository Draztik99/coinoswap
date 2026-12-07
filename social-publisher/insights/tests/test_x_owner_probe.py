import unittest,sys
from pathlib import Path
from datetime import datetime,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from x_owner_probe import summarize,single_site,OWNER_ID
NOW=datetime(2026,12,7,12,tzinfo=timezone.utc)
def post(**kw):
    return dict(id="123",author_id=OWNER_ID,created_at="2026-12-07T11:00:00Z",entities={"urls":[{"expanded_url":"https://www.coinoswap.com/"}]},non_public_metrics={"url_link_clicks":0},**kw)
class OwnerTests(unittest.TestCase):
    def test_zero_is_measured(self):
        self.assertEqual(summarize({"data":[post()]},NOW)[0]["website_link_clicks"],0)
    def test_multiple_destinations_and_redirect(self):
        p=post();p["entities"]["urls"].append({"expanded_url":"https://x.com/CoinoSwap/status/999"})
        self.assertIsNone(summarize({"data":[p]},NOW)[0]["website_link_clicks"])
        p=post();p["entities"]["urls"][0]["unwound_url"]="https://example.org/"
        self.assertFalse(single_site(p))
    def test_wrong_owner(self):
        p=post();p["author_id"]="999"
        with self.assertRaises(ValueError):summarize({"data":[p]},NOW)
    def test_old_or_missing_metric(self):
        p=post();p["created_at"]="2026-11-01T00:00:00Z"
        self.assertEqual(summarize({"data":[p]},NOW),[])
        p=post();p["non_public_metrics"]={}
        self.assertIsNone(summarize({"data":[p]},NOW)[0]["website_link_clicks"])
if __name__=="__main__":unittest.main()
