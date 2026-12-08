import sys,unittest
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from audience import collect,observation,meta_count,InstagramUnavailable,instagram_public_count,IG_READBACK_VERSION,linkedin_public_count,LINKEDIN_COUNT_URL
from model import PAGE_ID
NOW=datetime.fromisoformat('2026-12-07T18:00:00+02:00')
class AudienceTests(unittest.TestCase):
    def test_manual_buffer_baseline_is_dated_and_native_status_remains_separate(self):
        from audience import manual_observations,MANUAL_SOURCE
        import tempfile,json
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'observations.json'
            base=dict(account='CoinoSwap',date_sast=NOW.date().isoformat(),source=MANUAL_SOURCE)
            path.write_text(json.dumps({'schema':1,'observations':[dict(base,platform='linkedin',count=16),dict(base,platform='instagram',count=25),dict(base,platform='instagram',count=True,date_sast='2026-12-06'),dict(base,platform='facebook',count=999)]}))
            manual=manual_observations(NOW,path)
            self.assertEqual(set(manual),{'instagram','linkedin'})
            self.assertEqual(len(manual['instagram']),1)
            state=collect({},NOW,'',manual=manual)
            self.assertEqual(state['linkedin']['latest']['count'],16)
            self.assertEqual(state['instagram']['latest']['count'],25)
            self.assertEqual(state['linkedin']['status'],'not_configured')
            self.assertEqual(state['instagram']['latest']['source'],MANUAL_SOURCE)
            native=Mock(return_value={'count':26,'at':NOW.isoformat()})
            later=collect({'audience':state},NOW,'fake',allow_reads=True,instagram_token='fake',instagram=native,meta=Mock(side_effect=ValueError()),telegram=Mock(side_effect=ValueError()),manual=manual)
            self.assertEqual(later['instagram']['latest']['count'],26)
            self.assertNotIn('source',later['instagram']['latest'])
    def test_same_day_manual_update_replaces_previous_manual_not_native(self):
        from audience import MANUAL_SOURCE,MANUAL_LINKEDIN_SOURCE,manual_observations
        import json,tempfile
        day=NOW.date().isoformat()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'observations.json'
            row=dict(platform='linkedin',account='CoinoSwap',date_sast=day,count=16,source=MANUAL_SOURCE)
            path.write_text(json.dumps({'schema':1,'observations':[row]}))
            old=collect({},NOW,'',manual=manual_observations(NOW,path))
            self.assertEqual(old['linkedin']['latest']['count'],16)
            row.update(count=17,source=MANUAL_LINKEDIN_SOURCE)
            path.write_text(json.dumps({'schema':1,'observations':[row]}))
            updated=collect({'audience':old},NOW,'',manual=manual_observations(NOW,path))
            self.assertEqual(updated['linkedin']['latest']['count'],17)
            self.assertEqual(updated['linkedin']['daily'][day]['count'],17)
            self.assertEqual(updated['linkedin']['latest']['source'],MANUAL_LINKEDIN_SOURCE)
            native={'count':18,'at':NOW.isoformat()}
            newer=collect({'audience':updated},NOW,'',manual=manual_observations(NOW,path),allow_reads=True,linkedin_token='fake',linkedin=Mock(return_value=native),meta=Mock(side_effect=ValueError()),telegram=Mock(side_effect=ValueError()))
            self.assertEqual(newer['linkedin']['latest']['count'],18)
    def test_once_daily_and_unknown_not_zero(self):
        meta=Mock(return_value={'count':12,'at':NOW.isoformat()})
        telegram=Mock(return_value={'subscribers':344,'at':NOW.isoformat()})
        a=collect({},NOW,'fake',allow_reads=True,meta=meta,telegram=telegram)
        self.assertEqual(a['facebook']['latest']['count'],12)
        self.assertEqual(a['telegram']['latest']['count'],344)
        self.assertIsNone(a['linkedin']['latest'])
        self.assertEqual(a['linkedin']['status'],'not_configured')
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
        self.assertEqual(a['instagram']['readback_version'],IG_READBACK_VERSION)
        before=meta.call_count
        collect({'audience':a},NOW+timedelta(minutes=30),'fake',allow_reads=True,meta=meta,telegram=Mock())
        self.assertEqual(meta.call_count,before)
    def test_daytime_two_hour_slots_only_for_facebook_and_telegram(self):
        start=NOW.replace(hour=0)
        meta=Mock(side_effect=lambda token,p,n:{'count':23,'at':n.isoformat()})
        tg=Mock(side_effect=lambda n:{'subscribers':344,'at':n.isoformat()})
        state=collect({},start,'fake',allow_reads=True,meta=meta,telegram=tg)
        for hour in range(1,24):
            for minute in (0,30):
                n=start.replace(hour=hour,minute=minute)
                state=collect({'audience':state},n,'fake',allow_reads=True,meta=meta,telegram=tg)
        self.assertEqual([c.args[2].hour for c in meta.call_args_list if c.args[1]=='facebook'],[0,10,12,14,16,18])
        self.assertEqual([c.args[0].hour for c in tg.call_args_list],[0,10,12,14,16,18])
        self.assertEqual(sum(c.args[1]=='instagram' for c in meta.call_args_list),1)
        self.assertEqual(set(state['facebook']['daytime_attempts']),{'10','12','14','16','18'})
        self.assertEqual(state['facebook']['latest']['at'],start.replace(hour=18).isoformat())
        self.assertEqual(len(state['facebook']['daily']),1)
    def test_daytime_failure_blocks_repeated_requests_until_next_day(self):
        start=NOW.replace(hour=10)
        meta=Mock(side_effect=lambda token,p,n:{'count':23,'at':n.isoformat()})
        tg=Mock(side_effect=ValueError('provider unavailable'))
        state=collect({},start,'fake',allow_reads=True,meta=meta,telegram=tg)
        self.assertTrue(state['telegram']['daytime_blocked'])
        state=collect({'audience':state},start.replace(hour=12),'fake',allow_reads=True,meta=meta,telegram=tg)
        self.assertEqual(tg.call_count,1)
        state=collect({'audience':state},start+timedelta(days=1),'fake',allow_reads=True,meta=meta,telegram=tg)
        self.assertEqual(tg.call_count,2)
    def test_delayed_heartbeat_no_catchup_or_early_recheck(self):
        n=NOW.replace(hour=11,minute=45)
        meta=Mock(side_effect=lambda token,p,t:{'count':23,'at':t.isoformat()})
        tg=Mock(side_effect=lambda t:{'subscribers':344,'at':t.isoformat()})
        state=collect({},n,'fake',allow_reads=True,meta=meta,telegram=tg)
        state=collect({'audience':state},n.replace(hour=12),'fake',allow_reads=True,meta=meta,telegram=tg)
        self.assertEqual(tg.call_count,1)
        state=collect({'audience':state},n.replace(hour=14),'fake',allow_reads=True,meta=meta,telegram=tg)
        self.assertEqual(tg.call_count,2)
        self.assertEqual(set(state['telegram']['daytime_attempts']),{'10','14'})
    def test_direct_instagram_public_count_identity_and_daily_budget(self):
        reader=Mock(return_value={'user_id':'123','username':'coinoswap','followers_count':42})
        self.assertEqual(instagram_public_count('fake',NOW,reader)['count'],42)
        reader.return_value['username']='different'
        with self.assertRaises(InstagramUnavailable):instagram_public_count('fake',NOW,reader)
        native=Mock(return_value={'count':42,'at':NOW.isoformat()})
        meta=Mock(return_value={'count':12,'at':NOW.isoformat()})
        tg=Mock(return_value={'subscribers':344,'at':NOW.isoformat()})
        a=collect({},NOW,'fake',allow_reads=True,meta=meta,telegram=tg,instagram_token='fake',instagram=native)
        self.assertEqual(a['instagram']['latest']['count'],42)
        self.assertEqual(a['instagram']['source'],'Instagram Login verified public follower count')
        collect({'audience':a},NOW+timedelta(minutes=15),'fake',allow_reads=True,meta=meta,telegram=tg,instagram_token='fake',instagram=native)
        native.assert_called_once()
        self.assertEqual(meta.call_count,1)
    def test_linkedin_native_count_uses_pinned_org_and_one_daily_get(self):
        import json
        from unittest.mock import MagicMock
        opener=Mock()
        response=MagicMock()
        response.__enter__.return_value=response
        response.read.return_value=json.dumps({'firstDegreeSize':17,'private':'NEVER EXPORT'}).encode()
        opener.open.return_value=response
        self.assertEqual(linkedin_public_count('fake',NOW,opener),{'count':17,'at':NOW.isoformat()})
        request=opener.open.call_args.args[0]
        self.assertEqual(request.full_url,LINKEDIN_COUNT_URL)
        self.assertEqual(request.get_method(),'GET')
        native=Mock(return_value={'count':17,'at':NOW.isoformat()})
        meta=Mock(return_value={'count':12,'at':NOW.isoformat()})
        tg=Mock(return_value={'subscribers':344,'at':NOW.isoformat()})
        a=collect({},NOW,'fake',allow_reads=True,meta=meta,telegram=tg,linkedin_token='fake',linkedin=native)
        self.assertEqual(a['linkedin']['latest']['count'],17)
        collect({'audience':a},NOW+timedelta(minutes=15),'fake',allow_reads=True,meta=meta,telegram=tg,linkedin_token='fake',linkedin=native)
        native.assert_called_once()
if __name__=='__main__':unittest.main()
