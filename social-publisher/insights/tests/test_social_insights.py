import sys,unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dashboard import render
class InsightsTests(unittest.TestCase):
    def test_verified_feed_filters_and_click_scope(self):
        html=render(posts=[],now=datetime.fromisoformat('2026-12-07T12:00:00+02:00'))
        for item in ('id="si-period"','id="si-channel"','id="si-ctr"','id="si-link-platforms"','id="si-link-series"','id="si-exposure-label"','Views / impressions','id="xa-followers"','id="xa-growth"','id="xa-top"','id="xa-periods"','id="xa-campaigns"'):
            self.assertIn(item,html)
        self.assertNotIn('id="si-follower-tile"',html)
        self.assertNotIn('Completed swaps from social',html)
        self.assertNotIn('Website traffic</div>',html)
if __name__=='__main__':unittest.main()
