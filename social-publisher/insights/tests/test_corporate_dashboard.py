"""Tests for the 2026 dashboard's operational measures and visual sections."""
import sys,unittest
from pathlib import Path
from datetime import datetime,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dashboard import operations,upcoming_slots,elapsed_unverified_slots,scheduled_publication,donut,render,exposure_label
from model import FIELDS
NOW=datetime.fromisoformat("2026-12-06T19:00:00+02:00")
def post(mode="MANUAL",platform="facebook",at=NOW):
    return dict(platform=platform,provider_post_id="example",campaign_key="daily_rates",
        date_sast=at.date().isoformat(),published_at_sast=at.isoformat(),mode=mode,
        public_url="https://www.facebook.com/123",metrics={k:None for k in FIELDS},collected_at_sast=None)
class CorporateDashboardTests(unittest.TestCase):
    def test_calendar_and_manual_classification(self):
        self.assertTrue(scheduled_publication(post("RANDOMIZED")))
        self.assertFalse(scheduled_publication(post("MANUAL_LIVE_TEST")))
        self.assertFalse(scheduled_publication(post(None)))
        cards,_,health=operations([post("RANDOMIZED"),post("MANUAL_LIVE_TEST")],NOW,[dict(status="FAILED",date_sast="2026-12-06")])
        self.assertIn("Scheduled published this month",cards)
        self.assertNotIn("Recorded failed today",cards)
        self.assertNotIn("Successful today",cards)
        self.assertIn("Recorded failures",health)
        self.assertIn("Failure and pending counts cover stored Buffer receipts only",health)
        self.assertIn("No overall success rate is inferred",health)
    def test_upcoming_is_bounded(self):
        events=upcoming_slots(NOW,[])
        self.assertTrue(events)
        self.assertTrue(all(NOW<t<=NOW+timedelta(days=7) for t,_,_ in events))
        self.assertEqual(len([e for e in events if e[1]=="weekly_gainers"]),1)
    def test_visual_sections_and_no_fake_traffic(self):
        html=render(posts=[post()],now=NOW)
        for token in ('class="sidebar"','Platform share','Content type distribution','Posts with metric values','conic-gradient','Upcoming scheduled posts','First-party incoming traffic tracking is deferred','Publishing health today'):
            self.assertIn(token,html)
        self.assertNotIn("Metrics coverage</h3>",html)
        self.assertNotIn("Scheduled published today</div>",html)
        self.assertNotIn("<script>",html)
        self.assertNotIn("__SUNRISE__",html)
    def test_elapsed_slots_distinguish_missing_receipt_from_failure_and_holidays(self):
        now=datetime.fromisoformat("2026-12-11T20:00:00+02:00")
        rows=elapsed_unverified_slots(now,[])
        self.assertEqual(len(rows),15)
        verified={**post(platform="facebook",at=now), "campaign_key":"weekly_gainers"}
        self.assertEqual(len(elapsed_unverified_slots(now,[verified])),14)
        self.assertEqual(elapsed_unverified_slots(datetime.fromisoformat("2026-12-25T20:00:00+02:00"),[]),[])
    def test_exposure_grace_matches_linkedin_and_zero_is_real(self):
        p=post(platform="linkedin",at=NOW-timedelta(hours=30))
        self.assertEqual(exposure_label(p,NOW),"Pending")
        self.assertEqual(exposure_label(p,NOW+timedelta(hours=19)),"Unavailable")
        p["impressions"]=1
        self.assertEqual(exposure_label(p,NOW),"1 impression")
    def test_empty_donut(self):
        self.assertIn("0%",donut("Empty",[("Facebook",0,"#123456")],"Posts"))
if __name__=="__main__":unittest.main()
