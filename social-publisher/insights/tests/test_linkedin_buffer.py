import json,sys,tempfile,unittest
from datetime import datetime,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from linkedin_buffer import snapshot,verified_receipts,verify_published_insights,reconcile,collect,CHANNEL_ID,ORG_ID
from model import AnalyticsError
from unittest.mock import patch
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
    def test_verified_analytics_accept_content_drift_only(self):
        row=dict(ROW,caption='original',buffer_asset_id='asset123')
        channel={'id':CHANNEL_ID,'organizationId':ORG_ID}
        post={'id':row['buffer_post_id'],'channelId':CHANNEL_ID,'schedulingType':'automatic','status':'sent','sentAt':NOW.isoformat(),'externalLink':row['public_url'],'text':'normalized','assets':[]}
        self.assertTrue(verify_published_insights(row,post,channel))
        for field,value in [('id','other'),('channelId','other'),('status','scheduled'),('schedulingType','manual'),('sentAt',(NOW+timedelta(seconds=1)).isoformat()),('externalLink','https://www.linkedin.com/feed/update/urn:li:share:456')]:
            with self.subTest(field=field),self.assertRaises(AnalyticsError):
                verify_published_insights(row,dict(post,**{field:value}),channel)
        with self.assertRaises(AnalyticsError):
            verify_published_insights(row,post,dict(channel,organizationId='other'))
        with self.assertRaises(AnalyticsError):
            reconcile(dict(row,status='ACCEPTED'),post)
    def test_collect_stable_identity_preserves_receipt_and_records_metrics(self):
        row=dict(ROW,caption='original',buffer_asset_id='asset123')
        channel={'id':CHANNEL_ID,'organizationId':ORG_ID}
        post={'id':row['buffer_post_id'],'channelId':CHANNEL_ID,'schedulingType':'automatic','status':'sent','sentAt':NOW.isoformat(),'externalLink':row['public_url'],'text':'normalized','assets':[],'metricsUpdatedAt':NOW.isoformat(),'metrics':[{'type':'impressions','unit':'count','value':9}]}
        with tempfile.TemporaryDirectory() as temp:
            docs=Path(temp)/'docs'
            receipt=docs/'daily-rates/linkedin-publications/2026-12-06.json'
            receipt.parent.mkdir(parents=True)
            receipt.write_text(json.dumps(row))
            before=receipt.read_bytes()
            with patch('linkedin_buffer.exact_posts',return_value=({row['buffer_post_id']:post},0,0)):
                result=collect(docs=docs,now=NOW,api=object(),verified_channel=channel,exact_batches=1)
            self.assertEqual(result['failures'],0)
            self.assertEqual(result['verified'],1)
            self.assertEqual(receipt.read_bytes(),before)
            saved=list((docs/'social-analytics/snapshots/linkedin-buffer').rglob('*.json'))
            self.assertEqual(len(saved),1)
            self.assertEqual(json.loads(saved[0].read_text())['impressions'],9)
if __name__=='__main__': unittest.main()
