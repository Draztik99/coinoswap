import sys,unittest
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import patch,Mock
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from x_public_metrics import collect,parse,apply,read,MAX_DAILY_IDS
NOW=datetime.fromisoformat('2026-12-07T12:00:00+02:00')
def receipt(i):
    return dict(public_url='https://x.com/CoinoSwap/status/'+str(i),provider_post_id='buffer:'+str(i),published_at_sast=(NOW-timedelta(hours=24,minutes=i)).isoformat())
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
            self.assertEqual(reader.call_args.args[0],['3'])
            self.assertEqual(result['attempted_ids'],['1','3'])
            result=collect({'x_direct':result},NOW+timedelta(hours=1),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_count,1)
            self.assertEqual(result['status'],'budget_limited')
    def test_yesterday_missing_is_recovered_before_new_posts(self):
        reader=Mock(return_value={})
        old=receipt(3)
        new={**receipt(1),'published_at_sast':(NOW-timedelta(hours=1)).isoformat()}
        with patch('x_public_metrics.verified_receipts',return_value=[old,new]):
            result=collect({},NOW,'secret',reader=reader,enabled=True)
            self.assertEqual(reader.call_args.args[0],['3'])
            self.assertEqual(result['attempted_ids'],['3'])
            result=collect({'x_direct':result},NOW+timedelta(hours=1),'secret',reader=reader,enabled=True)
            self.assertEqual(reader.call_count,1)
    def test_immature_posts_wait_without_spending_budget(self):
        reader=Mock()
        new={**receipt(1),'published_at_sast':(NOW-timedelta(hours=2)).isoformat()}
        with patch('x_public_metrics.verified_receipts',return_value=[new]):
            state=collect({},NOW,'secret',reader=reader,enabled=True)
        self.assertEqual(state['status'],'waiting_for_sample_age')
        reader.assert_not_called()
    def test_weekend_overflow_and_oldest_first(self):
        reader=Mock(return_value={})
        old={**receipt(7),'published_at_sast':(NOW-timedelta(days=3)).isoformat()}
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1),receipt(2),old]):
            state=collect({},NOW,'secret',reader=reader,enabled=True)
        self.assertEqual(reader.call_args.args[0],['7','2'])
        self.assertEqual(len(state['attempted_ids']),2)
    def test_spare_capacity_refreshes_oldest_observation_after_20(self):
        reader=Mock(return_value={})
        rows=[receipt(1),receipt(2)]
        previous={'x_direct':{'utc_day':'2026-12-07','attempted_ids':[], 'measurements':{'1':{'at':(NOW-timedelta(hours=30)).isoformat(),'values':{'impressions':4}},'2':{'at':NOW.isoformat(),'values':{'impressions':5}}}}}
        with patch('x_public_metrics.verified_receipts',return_value=rows):
            collect(previous,NOW,'secret',reader=reader,enabled=True)
            reader.assert_not_called()
            collect(previous,NOW.replace(hour=20),'secret',reader=reader,enabled=True)
        self.assertEqual(reader.call_args.args[0],['1'])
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
