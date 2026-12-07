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
    def test_empty_refresh_preserves_measurement_and_timestamp(self):
        old=export([post()],[],NOW)
        p=post(NOW+timedelta(hours=1))
        p['metrics']=dict.fromkeys(FIELDS)
        result=export([p],[],NOW+timedelta(hours=1),old)
        self.assertEqual(result['posts'][0]['metrics']['views'],7)
        self.assertEqual(result['posts'][0]['collected_at_sast'],NOW.isoformat())
        self.assertEqual(result['coverage'],[1,0])
    def test_new_valid_zero_replaces_old_positive(self):
        old=export([post()],[],NOW)
        p=post(NOW+timedelta(hours=1))
        p['metrics']['views']=0
        result=export([p],[],NOW+timedelta(hours=1),old)
        self.assertEqual(result['posts'][0]['metrics']['views'],0)
        self.assertEqual(result['posts'][0]['collected_at_sast'],p['collected_at_sast'])
    def test_empty(self):
        self.assertEqual(export([],[],NOW)['coverage'],[0,0])
class TelegramSubscribersTests(unittest.TestCase):
    def test_exact_public_count(self):
        from telegram_collector import public_subscribers,channel_observation
        html='<div class="tgme_page_extra">344 subscribers</div>'
        self.assertEqual(public_subscribers(html),344)
        self.assertEqual(public_subscribers('<div class="tgme_page_extra">1 234 subscribers</div>'),1234)
        self.assertEqual(channel_observation(NOW,fetch=lambda:html)["at"],NOW.isoformat())
    def test_missing_or_approximate_count_rejected(self):
        from telegram_collector import public_subscribers
        from model import AnalyticsError
        for html in ('<div>344 subscribers</div>','<div class="tgme_page_extra">3.4K subscribers</div>','<div class="tgme_page_extra">12 members</div>','<div class="tgme_page_extra">2 subscribers</div>'*2):
            with self.assertRaises(AnalyticsError):
                public_subscribers(html)
class BufferHeartbeatTests(unittest.TestCase):
    def test_safe_buffer_aggregate_export(self):
        import json,tempfile
        from heartbeat import buffer_summaries
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            item={'platform':'instagram','start':'2026-11-08','end':'2026-12-07',
                  'collected_at':NOW.isoformat(),'metrics':{'postCount':5,'reactions':2,'comments':0,'engagementRate':11.11,'private':123},'secret':'NEVER EXPORT'}
            (root/'buffer-summary-instagram.json').write_text(json.dumps(item))
            (root/'buffer-summary-linkedin.json').write_text(json.dumps({**item,'platform':'linkedin','collected_at':(NOW+timedelta(hours=1)).isoformat()}))
            result=buffer_summaries(root,NOW)
            self.assertEqual(list(result),['instagram'])
            self.assertEqual(result['instagram']['metrics'],{'postCount':5,'reactions':2,'comments':0,'engagementRate':11.11})
            self.assertNotIn('NEVER EXPORT',str(result))
            self.assertNotIn('private',str(result))
if __name__=='__main__':unittest.main()
