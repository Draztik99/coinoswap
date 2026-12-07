import json,sys,tempfile,unittest
from datetime import datetime,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from x_buffer import snapshot,verified_receipts,reconcile_pending,CHANNEL_ID,ORG_ID
from unittest.mock import Mock,patch
from dashboard import load_posts,render,select_latest_snapshots
from cloudflare_build import csv_report
NOW=datetime.fromisoformat('2026-12-06T18:10:52+02:00')
ROW=dict(platform='x',provider='Buffer',status='PUBLISHED',campaign_key='daily_rates',date_sast='2026-12-06',buffer_post_id='xpost123',channel_id=CHANNEL_ID,organization_id=ORG_ID,verification='BUFFER_AUTOMATIC_SENT_READBACK',published_at_sast=NOW.isoformat(),public_url='https://twitter.com/CoinoSwap/status/123',mode='MANUAL_LIVE_TEST')
class XInsightsTests(unittest.TestCase):
    def test_impressions_distinct_from_views_and_clicks_from_site_visits(self):
        post={'metricsUpdatedAt':NOW.isoformat(),'metrics':[{'type':'impressions','value':52,'unit':'count'},{'type':'reach','value':31,'unit':'count'},{'type':'clicks','value':4,'unit':'count'},{'type':'reactions','value':2,'unit':'count'},{'type':'retweets','value':3,'unit':'count'},{'type':'comments','value':0,'unit':'count'}]}
        result=snapshot(ROW,post,NOW)
        self.assertEqual(result['impressions'],52)
        self.assertEqual(result['clicks'],4)
        self.assertEqual(result['reposts'],3)
        self.assertEqual(result['metrics']['likes'],2)
        self.assertIsNone(result['metrics']['views'])
        self.assertIsNone(result['metrics']['link_clicks'])
        self.assertIsNone(result['metrics']['comments'])
        self.assertEqual(result['raw_metrics'],post['metrics'])
    def test_all_zero_metrics_wait_for_first_daily_sync(self):
        post={'metricsUpdatedAt':NOW.isoformat(),'metrics':[{'type':'impressions','value':0,'unit':'count'},{'type':'reactions','value':0,'unit':'count'},{'type':'comments','value':0,'unit':'count'},{'type':'reposts','value':0,'unit':'count'}]}
        result=snapshot(ROW,post,NOW)
        self.assertEqual(result['metric_status'],'awaiting_initial_sync')
        self.assertIsNone(result['impressions'])
        self.assertIsNone(result['metrics']['likes'])
    def test_latest_fetch_wins_when_buffer_metrics_timestamp_is_unchanged(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            base={'platform':'x','provider_post_id':'buffer:xpost123','collected_at_sast':NOW.isoformat(),'fetched_at_sast':NOW.isoformat(),'metrics':{},'date_sast':'2026-12-06','public_url':ROW['public_url']}
            folder=root/'x-buffer'/'xpost123'
            folder.mkdir(parents=True)
            (folder/'first.json').write_text(json.dumps(dict(base,metric_status='partial')))
            (folder/'second.json').write_text(json.dumps(dict(base,metric_status='awaiting_initial_sync',fetched_at_sast=(NOW+timedelta(minutes=10)).isoformat())))
            latest=select_latest_snapshots(root)
            self.assertEqual(latest[('x','buffer:xpost123')]['metric_status'],'awaiting_initial_sync')
    def test_pending_only_no_metrics_request(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'pending.json'
            api=Mock()
            with patch('x_buffer.load_records',return_value=[(path,dict(ROW)),(path,dict(ROW,status='ACCEPTED'))]),patch('x_buffer.reconcile') as reconcile:
                reconcile_pending(Path(temp),api=api)
            api.post.assert_called_once_with(ROW['buffer_post_id'],metrics=False)
            reconcile.assert_called_once()
            self.assertFalse((Path(temp)/'social-analytics').exists())
    def test_no_pending_no_network(self):
        api=Mock()
        with patch('x_buffer.load_records',return_value=[(Path('unused'),dict(ROW))]):
            result=reconcile_pending(api=api)
        self.assertEqual(result['status'],'NO_PENDING_DELIVERIES')
        api.post.assert_not_called()
    def test_no_metrics_no_snapshot(self):
        self.assertIsNone(snapshot(ROW,{'metricsUpdatedAt':NOW.isoformat(),'metrics':None},NOW))
    def test_publication_visible_before_metrics_and_csv(self):
        with tempfile.TemporaryDirectory() as temp:
            docs=Path(temp)/'docs'
            path=docs/'daily-rates/x-publications/2026-12-06.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(ROW))
            posts=load_posts(facebook_receipts=docs/'daily-rates/facebook-publications',snapshots=docs/'social-analytics/snapshots')
            self.assertEqual(len(posts),1)
            self.assertEqual(posts[0]['platform'],'x')
            self.assertIsNone(posts[0]['impressions'])
            page=render(posts=posts,now=NOW)
            self.assertIn('Tracked X posts',page)
            self.assertIn('Awaiting first Buffer sync',page)
            self.assertIn('Impressions',page)
            self.assertIn(ROW['public_url'],page)
            self.assertIn('x',csv_report(posts))
            path.write_text(json.dumps(dict(ROW,status='ACCEPTED')))
            self.assertEqual(verified_receipts(docs),[])
if __name__=='__main__': unittest.main()
