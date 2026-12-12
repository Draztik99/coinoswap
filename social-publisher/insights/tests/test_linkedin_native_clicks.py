import json,sys,tempfile,unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from linkedin_native_clicks import observations

class NativeClicksTest(unittest.TestCase):
    def test_verified_identity_zero_and_historical_cutoff(self):
        url="https://www.linkedin.com/feed/update/urn:li:share:1234"
        post=dict(platform="linkedin",public_url=url,date_sast="2026-12-11",campaign_key="daily_rates")
        row=dict(day="2026-12-11",campaign="daily_rates",receipt_url=url,activity_id="5678",observed_day="2026-12-12",clicks=0,impressions=12)
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"data.json"
            def write(rows):
                source.write_text(json.dumps(dict(schema=1,company_id="104669673",observations=rows)))
            write([row])
            self.assertEqual(observations([post],date(2026,12,12),source),[row])
            self.assertEqual(observations([post],date(2026,12,11),source),[])
            self.assertEqual(observations([],date(2026,12,12),source),[])
            write([dict(row,campaign="why_swap")])
            with self.assertRaises(ValueError):
                observations([post],date(2026,12,12),source)
            write([dict(row,clicks=True)])
            with self.assertRaises(ValueError):
                observations([post],date(2026,12,12),source)
