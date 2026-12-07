import sys,unittest
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import patch,Mock
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from x_public_metrics import collect,parse,apply,read,MAX_DAILY_IDS
NOW=datetime.fromisoformat('2026-12-07T12:00:00+02:00')
def receipt(i):
    return dict(public_url='https://x.com/CoinoSwap/status/'+str(i),provider_post_id='buffer:'+str(i),published_at_sast=(NOW-timedelta(minutes=i)).isoformat())
class XTests(unittest.TestCase):
    def test_public_zero_is_valid_and_unknown_is_not_zero(self):
        m=parse({'data':[{'id':'1','public_metrics':{'like_count':0,'impression_count':19,'reply_count':2,'quote_count':True}}]},['1'],NOW)
        self.assertEqual(m['1']['values']['likes'],0)
        self.assertIsNone(m['1']['values']['quotes'])
        self.assertIsNone(m['1']['values']['saves'])
        self.assertRaises(ValueError,parse,{'data':[{'id':'9','public_metrics':{}}]},['1'],NOW)
    def test_disabled_does_not_read(self):
        reader=Mock()
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1)]):
            state=collect({},NOW,'secret',reader=reader)
        reader.assert_not_called()
        self.assertEqual(state['status'],'disabled')
    def test_limit_and_cooldown(self):
        reader=Mock(return_value={})
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(i) for i in range(1,9)]):
            state=collect({},NOW,'secret',reader=reader,enabled=True)
            self.assertEqual(len(state['attempted_ids']),MAX_DAILY_IDS)
            self.assertEqual(reader.call_count,1)
            collect({'x_direct':state},NOW+timedelta(minutes=5),'secret',reader=reader,enabled=True)
            self.assertEqual(reader.call_count,1)
            state=collect({'x_direct':state},NOW+timedelta(minutes=30),'secret',reader=reader,enabled=True)
            self.assertEqual(len(state['attempted_ids']),MAX_DAILY_IDS)
            self.assertEqual(reader.call_count,1)
            self.assertEqual(state['status'],'budget_limited')
            self.assertNotIn('secret',str(state))
    def test_pilot_limit_never_exceeds_two_reads(self):
        reader=Mock(return_value={})
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(i) for i in range(1,9)]):
            state=collect({},NOW,'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(len(state['attempted_ids']),2)
            self.assertEqual(len(reader.call_args.args[0]),2)
            state=collect({'x_direct':state},NOW+timedelta(minutes=30),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(len(state['attempted_ids']),2)
            self.assertLessEqual(len(reader.call_args.args[0]),2)
    def test_unmeasured_post_first_and_no_same_day_rereads(self):
        reader=Mock(return_value={})
        state={'utc_day':'2026-12-07','attempted_ids':['1'],
               'measurements':{'1':{'values':{'impressions':12},'at':NOW.isoformat()}},
               'last_attempt':(NOW-timedelta(hours=1)).isoformat()}
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1),receipt(2),receipt(3)]):
            result=collect({'x_direct':state},NOW,'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_args.args[0],['2'])
            self.assertEqual(result['attempted_ids'],['1','2'])
            result=collect({'x_direct':result},NOW+timedelta(hours=1),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_count,1)
            self.assertEqual(result['status'],'budget_limited')
    def test_today_slots_not_spent_on_yesterday(self):
        reader=Mock(return_value={})
        old={**receipt(3),'published_at_sast':(NOW-timedelta(hours=24)).isoformat()}
        with patch('x_public_metrics.verified_receipts',return_value=[old]):
            result=collect({},NOW,'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(result['status'],'waiting_for_new_posts')
            reader.assert_not_called()
        with patch('x_public_metrics.verified_receipts',return_value=[old,receipt(1)]):
            result=collect({'x_direct':result},NOW,'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_args.args[0],['1'])
            self.assertEqual(result['attempted_ids'],['1'])
            result=collect({'x_direct':result},NOW.replace(hour=18),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_args.args[0],['3'])
    def test_credit_failure_blocks_same_utc_day(self):
        reader=Mock(side_effect=HTTPError('https://api.x.com',402,'credits',{},None))
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1)]):
            state=collect({},NOW,'secret',reader=reader,enabled=True)
            self.assertTrue(state['blocked'])
            collect({'x_direct':state},NOW+timedelta(hours=1),'secret',reader=reader,enabled=True)
        self.assertEqual(reader.call_count,1)
    def test_overlay_keeps_website_clicks_separate(self):
        p=dict(platform='x',provider_post_id='buffer:1',metrics={'link_clicks':None,'likes':None},collected_at_sast=None)
        state={'measurements':parse({'data':[{'id':'1','public_metrics':{'like_count':0,'impression_count':42}}]},['1'],NOW)}
        apply([p],state,[receipt(1)])
        self.assertEqual(p['metrics']['likes'],0)
        self.assertEqual(p['impressions'],42)
        self.assertIsNone(p['metrics']['link_clicks'])
        self.assertEqual(p['metrics_source'],'X API v2 public metrics')
    def test_official_source_overrides_later_buffer_observation(self):
        p=dict(platform='x',provider_post_id='buffer:1',metrics={'likes':99,'link_clicks':8},collected_at_sast=(NOW+timedelta(hours=1)).isoformat())
        state={'measurements':parse({'data':[{'id':'1','public_metrics':{'like_count':0,'impression_count':42}}]},['1'],NOW)}
        apply([p],state,[receipt(1)])
        self.assertEqual(p['metrics']['likes'],0)
        self.assertIsNone(p['metrics']['link_clicks'])
        self.assertEqual(p['impressions'],42)
        self.assertEqual(p['collected_at_sast'],NOW.isoformat(timespec='seconds'))
if __name__=='__main__':unittest.main()
