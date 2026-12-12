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
        for value in ('1','yesterday','7','14','30','60','90','180','365','wtd','mtd','last-month','qtd','last-quarter','ytd','last-year','all','custom'):
            self.assertIn('value="'+value+'"',html)
        for id in ('si-from','si-to','si-apply','si-range-error'):
            self.assertIn('id="'+id+'"',html)
        self.assertNotIn('id="si-follower-tile"',html)
        self.assertNotIn('Completed swaps from social',html)
        self.assertNotIn('Website traffic</div>',html)
    def test_outbound_scope_and_unavailable_labels(self):
        html=render(posts=[],now=datetime.fromisoformat('2026-12-12T19:00:00+02:00'))
        self.assertIn('Native post link clicks · excluding X',html)
        self.assertIn('Post link CTR · excluding X',html)
        self.assertIn('N/A means no usable count, not zero',html)
        self.assertNotIn('body[data-hide-unavailable="true"] .link-platforms b[data-missing="true"]',html)
        for platform in ('facebook','instagram','linkedin','telegram'):
            self.assertIn('id="link-'+platform+'-value">N/A</b>',html)
if __name__=='__main__':unittest.main()
