import json,sys,tempfile,unittest
from datetime import datetime,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from linkedin_buffer import snapshot,verified_receipts,CHANNEL_ID,ORG_ID
from dashboard import load_posts,render
from cloudflare_build import csv_report
NOW=datetime.fromisoformat('2026-12-06T18:10:52+02:00')
ROW=dict(platform='linkedin',provider='Buffer',status='PUBLISHED',campaign_key='daily_rates',date_sast='2026-12-06',buffer_post_id='linkedin123',channel_id=CHANNEL_ID,organization_id=ORG_ID,verification='BUFFER_AUTOMATIC_SENT_READBACK',published_at_sast=NOW.isoformat(),public_url='https://www.linkedin.com/feed/update/urn:li:share:123',mode='MANUAL_LIVE_TEST')
class LinkedInInsightsTests(unittest.TestCase):
    def test_impressions_distinct_from_views_and_clicks_from_site_visits(self):
        post={'metricsUpdatedAt':NOW.isoformat(),'metrics':[{'type':'impressions','value':52,'unit':'count'},{'type':'reach','value':31,'unit':'count'},{'type':'clicks','value':4,'unit':'count'},{'type':'reactions','value':2,'unit':'count'},{'type':'comments','value':0,'unit':'count'}]}
        result=snapshot(ROW,post,NOW)
        self.assertEqual(result['impressions'],52)
        self.assertEqual(result['clicks'],4)
        self.assertIsNone(result['metrics']['views'])
        self.assertIsNone(result['metrics']['link_clicks'])
        self.assertIsNone(result['metrics']['comments'])
        self.assertEqual(result['raw_metrics'],post['metrics'])
    def test_zero_filled_linkedin_reports_pending_then_unavailable(self):
        post={'metricsUpdatedAt':NOW.isoformat(),'metrics':[{'type':'impressions','value':0,'unit':'count'}]}
        self.assertEqual(snapshot(ROW,post,NOW)['metric_status'],'awaiting_initial_sync')
        self.assertEqual(snapshot(ROW,post,NOW+timedelta(hours=49))['metric_status'],'metrics_unavailable')
        self.assertIsNone(snapshot(ROW,post,NOW)['impressions'])
    def test_no_metrics_no_snapshot(self):
        self.assertIsNone(snapshot(ROW,{'metricsUpdatedAt':NOW.isoformat(),'metrics':None},NOW))
    def test_publication_visible_before_metrics_and_csv(self):
        with tempfile.TemporaryDirectory() as temp:
            docs=Path(temp)/'docs'
            path=docs/'daily-rates/linkedin-publications/2026-12-06.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(ROW))
            posts=load_posts(facebook_receipts=docs/'daily-rates/facebook-publications',snapshots=docs/'social-analytics/snapshots')
            self.assertEqual(len(posts),1)
            self.assertEqual(posts[0]['platform'],'linkedin')
            self.assertIsNone(posts[0]['impressions'])
            page=render(posts=posts,now=NOW)
            self.assertIn('Tracked LinkedIn posts',page)
            self.assertIn('AWAITING FIRST SYNC',page)
            self.assertIn('Buffer metrics unavailable',render(posts=posts,now=NOW+timedelta(hours=49)))
            self.assertIn(ROW['public_url'],page)
            self.assertIn('linkedin',csv_report(posts))
            path.write_text(json.dumps(dict(ROW,status='ACCEPTED')))
            self.assertEqual(verified_receipts(docs),[])
if __name__=='__main__': unittest.main()
