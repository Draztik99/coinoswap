import sys,unittest
from pathlib import Path
from datetime import datetime,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from heartbeat import export
from model import FIELDS
NOW=datetime.fromisoformat('2026-12-07T12:00:00+02:00')
def post(at=NOW):
    return dict(platform='facebook',provider_post_id='123',campaign_key='daily_rates',mode='RANDOMIZED',
        date_sast=NOW.date().isoformat(),published_at_sast=NOW.isoformat(),collected_at_sast=at.isoformat(),
        metrics={**dict.fromkeys(FIELDS),'views':7},caption='NEVER EXPORT',token='secret')
class HeartbeatTests(unittest.TestCase):
    def test_aggregate(self):
        d=export([post()],[],NOW)
        self.assertEqual(d['platforms']['facebook']['metrics'][1]['value'],7)
        self.assertIsNone(d['link_clicks']['value'])
        self.assertEqual(d['kpis'][4],1)
        self.assertNotIn('NEVER EXPORT',str(d))
        self.assertNotIn('secret',str(d))
    def test_preserve(self):
        old=export([post()],[],NOW)
        p=post(NOW-timedelta(hours=1));p['metrics']['views']=2
        self.assertEqual(export([p],[],NOW,old)['platforms']['facebook']['metrics'][1]['value'],7)
    def test_empty(self):
        self.assertEqual(export([],[],NOW)['coverage'],[0,0])
if __name__=='__main__':unittest.main()
