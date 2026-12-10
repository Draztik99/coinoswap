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
    def test_live_csv_provenance_is_sanitized_and_retained(self):
        p=post()
        p.update(provider='Meta Graph API',metrics_source='Meta Graph API v27.0 verified photo readback',
                 metric_status='partial',fetched_at_sast=NOW.isoformat())
        first=export([p],[],NOW)
        row=first['posts'][0]
        self.assertEqual(row['status'],'PUBLISHED')
        self.assertEqual(row['metrics_source'],'Meta Graph API verified photo readback')
        self.assertEqual(row['fetched_at_sast'],NOW.isoformat())
        self.assertEqual(row['metric_status'],'partial')
        p['metrics']=dict.fromkeys(FIELDS)
        p['metrics_source']='NEVER EXPORT SECRET'
        p['collected_at_sast']=(NOW+timedelta(hours=1)).isoformat()
        later=export([p],[],NOW+timedelta(hours=1),first)
        self.assertEqual(later['posts'][0]['fetched_at_sast'],NOW.isoformat())
        self.assertEqual(later['posts'][0]['metrics']['views'],7)
        self.assertNotIn('NEVER EXPORT SECRET',str(later))
    def test_facebook_upgrade_bypasses_only_free_cadence_once(self):
        from heartbeat import FACEBOOK_MEASUREMENT_REVISION,facebook_upgrade_due
        self.assertTrue(facebook_upgrade_due({'free_attempt_at':NOW.isoformat()},True))
        self.assertFalse(facebook_upgrade_due({},False))
        self.assertFalse(facebook_upgrade_due({'facebook_measurement_revision':FACEBOOK_MEASUREMENT_REVISION},True))
        self.assertTrue(facebook_upgrade_due({'facebook_measurement_revision':'older'},True))
    def test_verified_zero_link_clicks_reach_export(self):
        before=export([post()],[],NOW)
        later=NOW+timedelta(minutes=5)
        current=post(later)
        current['metrics']['link_clicks']=0
        result=export([current],[],later,before)
        self.assertEqual(result['link_clicks'],{'value':0,'available':1,'total':1})
        self.assertEqual(result['posts'][0]['metric_observed_at']['link_clicks'],later.isoformat())
    def test_historical_paid_sampling_defaults_to_off(self):
        from heartbeat import historical_x_sampling_allowed
        for env in ({},{'COINOSWAP_X_PRIVATE_PILOT_MODE':''},{'COINOSWAP_X_PRIVATE_PILOT_MODE':'true'},{'COINOSWAP_X_PRIVATE_PILOT_MODE':'typo'}):
            self.assertFalse(historical_x_sampling_allowed(env))
        self.assertTrue(historical_x_sampling_allowed({'COINOSWAP_X_PRIVATE_PILOT_MODE':'false'}))
    def test_production_heartbeat_allows_budgeted_historical_refresh(self):
        workflow=(Path(__file__).resolve().parents[3]/'.github/workflows/coinoswap-analytics-heartbeat.yml').read_text()
        self.assertIn("COINOSWAP_X_PRIVATE_PILOT_MODE: 'false'",workflow)
        self.assertNotIn("vars.COINOSWAP_HEARTBEAT_PREVIEW_EXCLUDED",workflow)
        self.assertIn("github.repository == 'Draztik99/coinoswap'",workflow)
        from heartbeat import historical_x_sampling_allowed
        self.assertTrue(historical_x_sampling_allowed({"COINOSWAP_X_PRIVATE_PILOT_MODE":"false"}))
        self.assertFalse(historical_x_sampling_allowed({"COINOSWAP_X_PRIVATE_PILOT_MODE":"true"}))
        from heartbeat import X_DAILY_LIMIT
        self.assertEqual(X_DAILY_LIMIT,6)
        self.assertIn("daily_limit=x_daily_limit(now)",Path(__file__).resolve().parents[1].joinpath("heartbeat.py").read_text())
    def test_budget_state_is_day_bound_and_does_not_mask_failure(self):
        from heartbeat import exhausted_x_budget
        state={'utc_day':'2026-12-07','attempted_ids':['1','2','3','4','5','6'],'status':'ok'}
        self.assertTrue(exhausted_x_budget(state,NOW))
        self.assertFalse(exhausted_x_budget(state,NOW+timedelta(days=1)))
        self.assertFalse(exhausted_x_budget({**state,'blocked':True},NOW))
        self.assertFalse(exhausted_x_budget({**state,'status':'http_403'},NOW))
        self.assertFalse(exhausted_x_budget({**state,'attempted_ids':['1','1','2']},NOW))
    def test_partial_refresh_keeps_independent_fields_with_original_timestamp(self):
        initial=post(NOW)
        initial['metrics']['reactions']=3
        old=export([initial],[],NOW)
        next_at=NOW+timedelta(hours=2)
        current=post(next_at)
        current['metrics']['views']=9
        result=export([current],[],next_at,old)
        row=result['posts'][0]
        self.assertEqual(row['metrics']['reactions'],3)
        self.assertEqual(row['metric_observed_at']['reactions'],NOW.isoformat())
        self.assertEqual(row['metric_observed_at']['views'],next_at.isoformat())
    def test_fresh_platform_check_does_not_hide_old_individual_posts(self):
        now=NOW+timedelta(days=3)
        old=post(NOW)
        new=post(now)
        new['provider_post_id']='456'
        missing=post(now)
        missing['provider_post_id']='789'
        missing['metrics']=dict.fromkeys(FIELDS)
        result=export([old,new,missing],[],now,checks={'facebook':{'at':now.isoformat(),'status':'ok'}})
        self.assertEqual(result['platforms']['facebook']['freshness'],{'primary':'views','active':3,'missing':1,'stale':1,'threshold_hours':30})
        self.assertEqual(result['platforms']['facebook']['last_metrics'],now.isoformat())
    def test_elapsed_unverified_not_reported_as_provider_failure(self):
        now=datetime.fromisoformat('2026-12-11T20:00:00+02:00')
        result=export([],[],now)
        self.assertEqual(result['delivery'],[0,0,0])
        self.assertEqual(len(result['elapsed_unverified']),15)
    def test_contradictory_unique_viewers_excluded_from_totals_but_raw_retained(self):
        p=post();p['metrics']['unique_viewers']=0
        result=export([p],[],NOW)
        self.assertEqual(result['posts'][0]['metrics']['unique_viewers'],0)
        self.assertEqual(result['platforms']['facebook']['metrics'][0],{'value':None,'available':0,'total':1})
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

class FreeCollectionDiagnostics(unittest.TestCase):
    def test_safe_reason_and_retained_counts(self):
        from heartbeat import free_collection_check
        from facebook_collector import CollectorUnavailable
        def bad():
            raise CollectorUnavailable('SECRET DO NOT EXPORT',reason='auth_http_429')
        result=free_collection_check('facebook',bad,NOW)
        self.assertEqual(result['status'],'error')
        self.assertEqual(result['reason'],'auth_http_429')
        self.assertNotIn('SECRET',str(result))
        prior=export([post()],[],NOW)
        final=export([post()],[],NOW,prior,{'facebook':result})
        self.assertEqual(final['platforms']['facebook']['measured'],1)
    def test_unexpected_reason_not_exposed(self):
        from heartbeat import free_collection_check
        def bad():raise ValueError('PRIVATE_TOKEN')
        result=free_collection_check('facebook',bad,NOW)
        self.assertEqual(result['reason'],'unexpected_collector_error')
        self.assertNotIn('PRIVATE_TOKEN',str(result))
