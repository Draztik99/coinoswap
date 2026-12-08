import sys,unittest
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from audience import collect,observation,meta_count,InstagramUnavailable
from model import PAGE_ID
NOW=datetime.fromisoformat('2026-12-07T18:00:00+02:00')
class AudienceTests(unittest.TestCase):
    def test_once_daily_and_unknown_not_zero(self):
        meta=Mock(return_value={'count':12,'at':NOW.isoformat()})
        telegram=Mock(return_value={'subscribers':344,'at':NOW.isoformat()})
        a=collect({},NOW,'fake',allow_reads=True,meta=meta,telegram=telegram)
        self.assertEqual(a['facebook']['latest']['count'],12)
        self.assertEqual(a['telegram']['latest']['count'],344)
        self.assertIsNone(a['linkedin']['latest'])
        self.assertEqual(a['linkedin']['status'],'not_supported')
        self.assertIsNone(a['facebook']['growth_30'])
        collect({'audience':a},NOW+timedelta(minutes=30),'fake',allow_reads=True,meta=meta,telegram=telegram)
        self.assertEqual(meta.call_count,2)
        self.assertEqual(telegram.call_count,1)
    def test_exact_baseline_and_negative_growth(self):
        old=NOW-timedelta(days=30)
        prev={'audience':{'facebook':{'daily':{old.date().isoformat():{'count':22,'at':old.isoformat()}}}}}
        a=collect(prev,NOW,'fake',allow_reads=True,meta=lambda *args:{'count':12,'at':NOW.isoformat()},telegram=lambda n:{'subscribers':344,'at':n.isoformat()})
        self.assertEqual(a['facebook']['growth_30'],-10)
        self.assertIsNone(a['facebook']['growth_7'])
    def test_reuse_existing_x_and_telegram(self):
        meta=Mock()
        a=collect({},NOW,'fake',meta=meta,x_account={'status':'ok','profile':{'at':NOW.isoformat(),'metrics':{'followers_count':3000}}},telegram_account={'subscribers':344,'at':NOW.isoformat()})
        self.assertEqual(a['x']['latest']['count'],3000)
        self.assertEqual(a['telegram']['latest']['count'],344)
        meta.assert_not_called()
    def test_retain_previous_count_when_provider_fails(self):
        old=NOW-timedelta(days=1)
        prev={'audience':{'facebook':{'latest':{'count':22,'at':old.isoformat()}}}}
        a=collect(prev,NOW,'fake',allow_reads=True,meta=Mock(side_effect=ValueError()),telegram=Mock(side_effect=ValueError()))
        self.assertEqual(a['facebook']['latest']['count'],22)
        self.assertEqual(a['facebook']['status'],'unavailable')
        self.assertEqual(a['facebook']['checked_day'],NOW.date().isoformat())
    def test_invalid_values_rejected(self):
        for v in (None,-1,True,'12'):
            self.assertIsNone(observation({'count':v,'at':NOW.isoformat()},NOW))
        self.assertIsNone(observation({'count':12,'at':(NOW+timedelta(seconds=1)).isoformat()},NOW))
    def test_linked_id_fallback_and_exact_identity(self):
        with patch('audience._safe_token',return_value=True),patch('audience.graph_get',side_effect=[
            {'id':PAGE_ID,'connected_instagram_account':{'id':'123'}},
            {'id':PAGE_ID,'connected_instagram_account':{'id':'123'}},
            {'id':'123','username':'coinoswap','followers_count':19}
        ]) as get:
            self.assertEqual(meta_count('fake','instagram',NOW)['count'],19)
            self.assertEqual(get.call_count,3)
            self.assertIn('/123?',get.call_args.kwargs['url'])
        with patch('audience._safe_token',return_value=True),patch('audience.graph_get',return_value={'id':PAGE_ID,'connected_instagram_account':{'username':'wrong','followers_count':19}}):
            with self.assertRaises(InstagramUnavailable):meta_count('fake','instagram',NOW)
    def test_missing_link_is_not_zero(self):
        with patch('audience._safe_token',return_value=True),patch('audience.graph_get',return_value={'id':PAGE_ID}):
            with self.assertRaisesRegex(InstagramUnavailable,'account_link_unavailable'):meta_count('fake','instagram',NOW)
    def test_upgrade_retries_existing_missing_count_once(self):
        old={'audience':{'instagram':{'checked_day':NOW.date().isoformat(),'status':'unavailable'}}}
        meta=Mock(side_effect=InstagramUnavailable('account_link_unavailable'))
        a=collect(old,NOW,'fake',allow_reads=True,meta=meta,telegram=Mock(side_effect=ValueError()))
        self.assertEqual(a['instagram']['reason'],'account_link_unavailable')
        self.assertIsNone(a['instagram']['latest'])
        self.assertEqual(a['instagram']['readback_version'],2)
        before=meta.call_count
        collect({'audience':a},NOW+timedelta(minutes=30),'fake',allow_reads=True,meta=meta,telegram=Mock())
        self.assertEqual(meta.call_count,before)
if __name__=='__main__':unittest.main()
