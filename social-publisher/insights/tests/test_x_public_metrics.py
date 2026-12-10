import sys,unittest
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import patch,Mock
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from x_public_metrics import collect,parse,apply,read,MAX_DAILY_IDS
NOW=datetime.fromisoformat('2026-12-07T12:00:00+02:00')
EVENING=NOW.replace(hour=20)
def receipt(i):
    return dict(public_url='https://x.com/CoinoSwap/status/'+str(i),provider_post_id='buffer:'+str(i),published_at_sast=(NOW-timedelta(hours=24,minutes=i)).isoformat())
class XTests(unittest.TestCase):
    def test_public_zero_is_valid_and_unknown_is_not_zero(self):
        m=parse({'data':[{'id':'1','public_metrics':{'like_count':0,'impression_count':19,'reply_count':2,'quote_count':True}}]},['1'],NOW)
        self.assertEqual(m['1']['values']['likes'],0)
        self.assertIsNone(m['1']['values']['quotes'])
        self.assertIsNone(m['1']['values']['saves'])
        self.assertRaises(ValueError,parse,{'data':[{'id':'9','public_metrics':{}}]},['1'],NOW)
    def test_three_distinct_ids_can_be_sampled_without_exceeding_cap(self):
        reader=Mock(return_value={})
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(i) for i in range(1,6)]):
            state=collect({},EVENING,'secret',reader=reader,enabled=True,daily_limit=3)
        self.assertEqual(len(state['attempted_ids']),3)
        self.assertEqual(len(reader.call_args.args[0]),3)
        self.assertLessEqual(len(state['attempted_ids']),MAX_DAILY_IDS)
    def test_disabled_does_not_read(self):
        reader=Mock()
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1)]):
            state=collect({},NOW,'secret',reader=reader)
        reader.assert_not_called()
        self.assertEqual(state['status'],'disabled')
    def test_limit_and_cooldown(self):
        reader=Mock(return_value={})
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(i) for i in range(1,9)]):
            state=collect({},EVENING,'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(len(state['attempted_ids']),2)
            self.assertEqual(reader.call_count,1)
            collect({'x_direct':state},EVENING+timedelta(minutes=5),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_count,1)
            state=collect({'x_direct':state},EVENING+timedelta(minutes=30),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(len(state['attempted_ids']),2)
            self.assertEqual(reader.call_count,1)
            self.assertEqual(state['status'],'budget_limited')
            self.assertNotIn('secret',str(state))
    def test_pilot_limit_never_exceeds_two_reads(self):
        reader=Mock(return_value={})
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(i) for i in range(1,9)]):
            state=collect({},EVENING,'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(len(state['attempted_ids']),2)
            self.assertEqual(len(reader.call_args.args[0]),2)
            state=collect({'x_direct':state},EVENING+timedelta(minutes=30),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(len(state['attempted_ids']),2)
            self.assertLessEqual(len(reader.call_args.args[0]),2)
    def test_unmeasured_post_first_and_no_premature_rereads(self):
        reader=Mock(return_value={})
        state={'utc_day':'2026-12-07','attempted_ids':['1'],
               'measurements':{'1':{'values':{'impressions':12},'at':EVENING.isoformat()}},
               'last_attempt':(EVENING-timedelta(hours=1)).isoformat()}
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1),receipt(2),receipt(3)]):
            result=collect({'x_direct':state},EVENING,'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_args.args[0],['3'])
            self.assertEqual(result['attempted_ids'],['1','3'])
            result=collect({'x_direct':result},EVENING+timedelta(minutes=15),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_count,1)
            self.assertEqual(result['status'],'partial')
    def test_today_precedes_backlog_and_reserves_second_slot(self):
        old=receipt(3)
        first={**receipt(1),'published_at_sast':(NOW-timedelta(hours=1)).isoformat()}
        second={**receipt(2),'published_at_sast':NOW.replace(hour=13).isoformat()}
        reader=Mock(side_effect=lambda ids,token,now:{i:dict(at=now.isoformat(),values={'impressions':10}) for i in ids})
        with patch('x_public_metrics.verified_receipts',return_value=[old,first,second]):
            state=collect({},NOW,'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_args.args[0],['1'])
            state=collect({'x_direct':state},NOW.replace(hour=13,minute=30),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(set(reader.call_args.args[0]),{'1','2'})
            self.assertEqual(state['attempted_ids'],['1','2'])
    def test_immature_posts_wait_without_spending_budget(self):
        reader=Mock()
        new={**receipt(1),'published_at_sast':(NOW-timedelta(minutes=29)).isoformat()}
        with patch('x_public_metrics.verified_receipts',return_value=[new,receipt(3)]):
            state=collect({},NOW,'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(state['status'],'waiting_for_sample_age')
            reader.assert_not_called()
    def test_morning_backlog_waits_for_today_slots(self):
        reader=Mock()
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1),receipt(2)]):
            collect({},NOW.replace(hour=8),'secret',reader=reader,enabled=True,daily_limit=2)
            reader.assert_not_called()
            state=collect({},EVENING,'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(len(state['attempted_ids']),2)
    def test_weekend_overflow_and_oldest_first(self):
        reader=Mock(return_value={})
        old={**receipt(7),'published_at_sast':(EVENING-timedelta(days=3)).isoformat()}
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1),receipt(2),old]):
            state=collect({},EVENING,'secret',reader=reader,enabled=True,daily_limit=2)
        self.assertEqual(reader.call_args.args[0],['7','2'])
        self.assertEqual(len(state['attempted_ids']),2)
    def test_spare_capacity_refreshes_oldest_observation_after_20(self):
        reader=Mock(return_value={})
        rows=[{**receipt(1),'published_at_sast':(NOW-timedelta(days=3)).isoformat()},receipt(2)]
        previous={'x_direct':{'utc_day':'2026-12-07','attempted_ids':[], 'measurements':{'1':{'at':(NOW-timedelta(hours=30)).isoformat(),'values':{'impressions':4}},'2':{'at':NOW.isoformat(),'values':{'impressions':5}}}}}
        with patch('x_public_metrics.verified_receipts',return_value=rows):
            collect(previous,NOW,'secret',reader=reader,enabled=True,daily_limit=2)
            reader.assert_not_called()
            collect(previous,NOW.replace(hour=20),'secret',reader=reader,enabled=True,daily_limit=2)
        self.assertEqual(reader.call_args.args[0],['1'])
    def test_credit_failure_blocks_same_utc_day(self):
        reader=Mock(side_effect=HTTPError('https://api.x.com',402,'credits',{},None))
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1)]):
            state=collect({},EVENING,'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertTrue(state['blocked'])
            collect({'x_direct':state},EVENING+timedelta(hours=1),'secret',reader=reader,enabled=True,daily_limit=2)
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
    def test_dec7_early_sample_recovers_automatically_with_spare_slot(self):
        now=datetime.fromisoformat('2026-12-08T20:48:00+02:00')
        why={**receipt(1),'published_at_sast':'2026-12-07T11:18:13+02:00'}
        daily={**receipt(2),'published_at_sast':'2026-12-07T13:48:25+02:00'}
        previous={'x_direct':{'utc_day':'2026-12-08','attempted_ids':['2'],'last_attempt':'2026-12-08T10:20:16+02:00','measurements':{
            '1':{'at':'2026-12-07T12:48:24+02:00','values':{'impressions':57}},
            '2':{'at':'2026-12-08T10:20:16+02:00','values':{'impressions':70}}}}}
        reader=Mock(return_value={'1':{'at':now.isoformat(),'values':{'impressions':100}}})
        with patch('x_public_metrics.verified_receipts',return_value=[why,daily]):
            result=collect(previous,now,'secret',reader=reader,enabled=True,daily_limit=2)
            reader.assert_called_once_with(['1'],'secret',now)
            self.assertEqual(result['measurements']['1']['values']['impressions'],100)
            self.assertEqual(result['attempted_ids'],['2','1'])
            collect({'x_direct':result},now+timedelta(minutes=15),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_count,1)
    def test_weekly_reserved_refresh_even_with_initial_backlog(self):
        now=datetime.fromisoformat('2026-12-13T20:00:00+02:00')
        rows=[{**receipt(i),'published_at_sast':(now-timedelta(days=2+i)).isoformat()} for i in (1,2,3)]
        old={'x_direct':{'measurements':{'1':{'at':(now-timedelta(days=1, hours=1)).isoformat(),'values':{'impressions':12}}}}}
        reader=Mock(return_value={})
        with patch('x_public_metrics.verified_receipts',return_value=rows):
            state=collect(old,now,'secret',reader=reader,enabled=True,daily_limit=2)
        self.assertEqual(reader.call_args.args[0],['1','3'])
        self.assertEqual(len(state['attempted_ids']),2)
    def test_partial_without_impressions_does_not_erase_verified_count(self):
        now=NOW.replace(hour=20)
        old_at=(NOW-timedelta(hours=30)).isoformat()
        prior={'x_direct':{'measurements':{'1':{'at':old_at,'values':{'impressions':4,'likes':2}}}}}
        reader=Mock(return_value={'1':{'at':now.isoformat(),'values':{'likes':3,'impressions':None}}})
        with patch('x_public_metrics.verified_receipts',return_value=[{**receipt(1),'published_at_sast':(NOW-timedelta(days=3)).isoformat()}]):
            state=collect(prior,now,'secret',reader=reader,enabled=True,daily_limit=2)
        self.assertEqual(state['measurements']['1']['values']['impressions'],4)
        self.assertEqual(state['measurements']['1']['values']['likes'],3)
        self.assertEqual(state['measurements']['1']['at'],old_at)
    def test_partial_initial_without_impressions_is_retried(self):
        prior={'x_direct':{'measurements':{'1':{'at':EVENING.isoformat(),'values':{'likes':2}}}}}
        reader=Mock(return_value={})
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1)]):
            collect(prior,EVENING,'secret',reader=reader,enabled=True,daily_limit=2)
        self.assertEqual(reader.call_args.args[0],['1'])
    def test_half_hourly_rereads_reuse_only_today_ids(self):
        reader=Mock(side_effect=lambda ids,token,now:{i:dict(at=now.isoformat(),values={'impressions':100+now.hour*60+now.minute}) for i in ids})
        with patch('x_public_metrics.verified_receipts',return_value=[{**receipt(i),'published_at_sast':(NOW-timedelta(hours=1,minutes=i)).isoformat()} for i in (1,2,3)]):
            state=collect({},NOW,'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(state['attempted_ids'],['3','2'])
            for n in range(1,13):
                moment=NOW+timedelta(minutes=30*n)
                state=collect({'x_direct':state},moment,'secret',reader=reader,enabled=True,daily_limit=2)
                self.assertEqual(reader.call_args.args[0],['3','2'])
                self.assertEqual(state['measurements']['3']['values']['impressions'],100+moment.hour*60+moment.minute)
                self.assertEqual(reader.call_count,n+1)
                state=collect({'x_direct':state},moment+timedelta(minutes=5),'secret',reader=reader,enabled=True,daily_limit=2)
                self.assertEqual(reader.call_count,n+1)
            self.assertEqual(len(state['intraday_attempts']),13)
            state=collect({'x_direct':state},NOW.replace(hour=18,minute=30),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_count,13)
            self.assertEqual(state['attempted_ids'],['3','2'])
    def test_legacy_window_migration_and_no_duplicate_after_deploy(self):
        from x_public_metrics import prior_slots,intraday_slot
        self.assertEqual(prior_slots({'intraday_attempts':{'13':'2026-12-07T14:10:00+02:00','16':'2026-12-07T16:30:00+02:00'}},'2026-12-07'),
                         {'14:00':'2026-12-07T14:10:00+02:00','16:30':'2026-12-07T16:30:00+02:00'})
        self.assertIsNone(intraday_slot(NOW.replace(hour=9,minute=59)))
        self.assertEqual(intraday_slot(NOW.replace(hour=10)),'10:00')
        self.assertIsNone(intraday_slot(NOW.replace(hour=18,minute=1)))
    def test_partial_repeat_stops_additional_refreshes_for_day(self):
        reader=Mock(return_value={})
        prior={'x_direct':{'utc_day':'2026-12-07','attempted_ids':['1','2'],'measurements':{'1':{'at':NOW.isoformat(),'values':{'impressions':9}},'2':{'at':NOW.isoformat(),'values':{'impressions':8}}}}}
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1),receipt(2)]):
            state=collect(prior,NOW.replace(hour=13),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertTrue(state['intraday_blocked'])
            self.assertEqual(state['measurements']['1']['values']['impressions'],9)
            collect({'x_direct':state},NOW.replace(hour=14),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_count,1)
    def test_failed_intraday_window_not_retried_and_credit_error_blocks(self):
        reader=Mock(side_effect=HTTPError('https://api.x.com',402,'credits',{},None))
        prior={'x_direct':{'utc_day':'2026-12-07','attempted_ids':['1','2'],'measurements':{'1':{'at':NOW.isoformat(),'values':{'impressions':9}},'2':{'at':NOW.isoformat(),'values':{'impressions':8}}}}}
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1),receipt(2)]):
            state=collect(prior,NOW.replace(hour=13),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(set(state['intraday_attempts']),{'13:00'})
            self.assertTrue(state['blocked'])
            self.assertEqual(state['measurements']['1']['values']['impressions'],9)
            state=collect({'x_direct':state},NOW.replace(hour=16),'secret',reader=reader,enabled=True,daily_limit=2)
            self.assertEqual(reader.call_count,1)
    def test_intraday_does_not_reuse_prior_utc_day_ids(self):
        reader=Mock()
        prior={'x_direct':{'utc_day':'2026-12-06','attempted_ids':['1'],'measurements':{'1':{'at':NOW.isoformat(),'values':{'impressions':10}}},'intraday_attempts':{'13':'2026-12-06T13:00:00+02:00'}}}
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1)]):
            state=collect(prior,NOW.replace(hour=13),'secret',reader=reader,enabled=True,daily_limit=2)
            reader.assert_not_called()
            self.assertEqual(state['intraday_attempts'],{})
            self.assertEqual(state['attempted_ids'],[])
    def test_private_pilot_disables_historical_allocations(self):
        reader=Mock()
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1),receipt(2)]):
            state=collect({},EVENING,'secret',reader=reader,enabled=True,allow_history=False)
            self.assertEqual(state['attempted_ids'],[])
            reader.assert_not_called()
class ExpandedCoverageTests(unittest.TestCase):
    def test_morning_recovery_prioritizes_missing_and_oldest_then_today(self):
        now=NOW.replace(hour=9)
        old=[{**receipt(i),'published_at_sast':(now-timedelta(days=i)).isoformat()} for i in range(1,7)]
        today=[{**receipt(i),'published_at_sast':NOW.replace(hour=11+i-7).isoformat()} for i in (7,8)]
        prior={'x_direct':{'measurements':{str(i):{'at':(now-timedelta(hours=48+i)).isoformat(),'values':{'impressions':20}} for i in (2,3,4,5,6)}}}
        reader=Mock(side_effect=lambda ids,token,now:{i:dict(at=now.isoformat(),values={'impressions':30}) for i in ids})
        with patch('x_public_metrics.verified_receipts',return_value=old+today):
            state=collect(prior,now,'secret',reader=reader,enabled=True,daily_limit=6)
            self.assertEqual(reader.call_args.args[0],['1','6','5','4'])
            self.assertEqual(len(state['attempted_ids']),4)
            state=collect({'x_direct':state},NOW.replace(hour=13),'secret',reader=reader,enabled=True,daily_limit=6)
            self.assertEqual(set(state['attempted_ids']),{'1','4','5','6','7','8'})
            self.assertLessEqual(len(reader.call_args.args[0]),6)
    def test_friday_three_slots_are_protected(self):
        now=datetime.fromisoformat('2026-12-11T09:00:00+02:00')
        old=[{**receipt(i),'published_at_sast':(now-timedelta(days=i)).isoformat()} for i in range(1,7)]
        reader=Mock(return_value={})
        with patch('x_public_metrics.verified_receipts',return_value=old):
            state=collect({},now,'secret',reader=reader,enabled=True,daily_limit=6)
            self.assertEqual(len(state['attempted_ids']),3)
    def test_no_historical_reads_when_disabled(self):
        reader=Mock()
        with patch('x_public_metrics.verified_receipts',return_value=[receipt(1)]):
            collect({},NOW,'secret',reader=reader,enabled=True,daily_limit=6,allow_history=False)
            reader.assert_not_called()

if __name__=='__main__':unittest.main()

class TargetedRecoveryTests(unittest.TestCase):
    def test_only_two_overdue_ids_can_use_extra_slots_and_expire(self):
        from x_public_metrics import daily_ceiling,RECOVERY_IDS
        now=datetime.fromisoformat('2026-12-10T18:30:00+02:00')
        targets=sorted(RECOVERY_IDS)
        def real_receipt(i):
            return {**receipt(1),'public_url':'https://x.com/coinoswap/status/'+i,'published_at_sast':'2026-12-09T11:00:00+02:00'}
        rows=[real_receipt(i) for i in targets+['99']]
        prior={'x_direct':{'utc_day':'2026-12-10','attempted_ids':['1','2','3','4','5','6'],'measurements':{i:{'at':'2026-12-09T12:00:00+02:00','values':{'impressions':1}} for i in targets+['99']}}}
        reader=Mock(side_effect=lambda ids,token,now:{i:dict(at=now.isoformat(),values={'impressions':30}) for i in ids})
        with patch('x_public_metrics.verified_receipts',return_value=rows):
            result=collect(prior,now,'secret',reader=reader,enabled=True,daily_limit=8)
            self.assertEqual(set(reader.call_args.args[0]),set(targets))
            self.assertEqual(len(result['attempted_ids']),8)
        self.assertEqual(daily_ceiling(now+timedelta(days=1)),6)
