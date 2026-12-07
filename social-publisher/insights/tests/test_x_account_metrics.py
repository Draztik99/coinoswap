import sys,unittest
from pathlib import Path
from datetime import datetime,timedelta
from unittest.mock import Mock
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from x_account_metrics import collect,historical_records
NOW=datetime.fromisoformat('2026-12-07T12:00:00+02:00')
PROFILE={'data':{'id':'123','username':'CoinoSwap','public_metrics':{'followers_count':3000,'following_count':200,'tweet_count':551}}}
def timeline(now):
    return {'data':[{'id':'456','author_id':'123','text':'Why swap XLM?', 'created_at':(now-timedelta(days=3)).isoformat(),'public_metrics':{'impression_count':100,'like_count':0}}]}
class AccountTests(unittest.TestCase):
    def test_first_import_then_no_repeat(self):
        reader=Mock(side_effect=[PROFILE,timeline(NOW)])
        s=collect({},NOW,'secret',enabled=True,reader=reader)
        self.assertEqual(s['profile']['metrics']['followers_count'],3000)
        self.assertEqual(s['history']['456']['campaign_key'],'why_swap')
        self.assertEqual(s['history']['456']['values']['likes'],0)
        self.assertNotIn('secret',str(s));self.assertNotIn('Why swap XLM?',str(s))
        self.assertEqual(reader.call_args_list[1].args[1]['max_results'],10)
        collect({'x_account':s},NOW+timedelta(minutes=30),'secret',enabled=True,reader=reader)
        self.assertEqual(reader.call_count,2)
    def test_one_profile_per_day_and_no_history_until_week(self):
        reader=Mock(side_effect=[PROFILE,timeline(NOW),PROFILE])
        s=collect({},NOW,'secret',enabled=True,reader=reader)
        s=collect({'x_account':s},NOW+timedelta(days=1),'secret',enabled=True,reader=reader)
        self.assertEqual(reader.call_count,3)
        self.assertEqual(len(s['daily']),2)
    def test_pause_history_keeps_daily_profile_and_retained_history(self):
        reader=Mock(return_value=PROFILE)
        prior={'x_account':{'history':{'old':{'id':'old'}}}}
        s=collect(prior,NOW,'secret',enabled=True,reader=reader,history_enabled=False)
        self.assertEqual(reader.call_count,1)
        self.assertEqual(s['profile']['metrics']['followers_count'],3000)
        self.assertEqual(s['history'],prior['x_account']['history'])
        self.assertNotIn('history_attempt',s)
    def test_wrong_author_is_rejected(self):
        bad=timeline(NOW);bad['data'][0]['author_id']='999'
        with self.assertRaises(ValueError): historical_records(bad,'123',NOW,10,NOW-timedelta(days=2))
    def test_credit_block(self):
        reader=Mock(side_effect=HTTPError('https://api.x.com',402,'credits',{},None))
        s=collect({},NOW,'secret',enabled=True,reader=reader)
        self.assertEqual(s['status'],'http_402')
        collect({'x_account':s},NOW+timedelta(minutes=30),'secret',enabled=True,reader=reader)
        self.assertEqual(reader.call_count,1)
    def test_disabled_or_blocked_no_network(self):
        reader=Mock()
        collect({},NOW,'secret',reader=reader)
        collect({},NOW,'secret',enabled=True,blocked=True,reader=reader)
        reader.assert_not_called()
if __name__=='__main__':unittest.main()
