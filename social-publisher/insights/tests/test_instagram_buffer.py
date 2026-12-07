import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from instagram_buffer import snapshot, verified_receipts, load_records, verify_published_insights, CHANNEL_ID, ORGANIZATION_ID
from client import Block
from model import AnalyticsError
from dashboard import load_posts, render

NOW = datetime.fromisoformat('2026-12-06T14:10:00+02:00')


class InstagramBufferTests(unittest.TestCase):
    def test_verified_publication_identity_retains_edited_caption_and_asset(self):
        row=dict(status='PUBLISHED',verification='BUFFER_AUTOMATIC_SENT_READBACK',channel_id=CHANNEL_ID,
                 organization_id=ORGANIZATION_ID,buffer_post_id='buffer123',date_sast=NOW.date().isoformat(),
                 published_at_sast=NOW.isoformat(),public_url='https://www.instagram.com/p/ABC/',
                 caption='original',buffer_asset_id='asset1')
        channel=dict(id=CHANNEL_ID,organizationId=ORGANIZATION_ID)
        post=dict(id='buffer123',channelId=CHANNEL_ID,status='sent',schedulingType='automatic',
                  sentAt=NOW.isoformat(),externalLink=row['public_url'],text='edited',assets=[{'id':'asset2'}])
        original=dict(row)
        self.assertTrue(verify_published_insights(row,post,channel))
        self.assertEqual(row,original)
        for patch in ({'id':'different'},{'channelId':'different'},{'status':'scheduled'},
                      {'schedulingType':'notification'},{'sentAt':'2026-12-06T14:11:00+02:00'},
                      {'externalLink':'https://www.instagram.com/p/OTHER/'}):
            with self.assertRaises(Block):
                verify_published_insights(row,{**post,**patch},channel)
        with self.assertRaises(Block):
            verify_published_insights({**row,'status':'ACCEPTED'},post,channel)
        with self.assertRaises(Block):
            verify_published_insights(row,post,{**channel,'organizationId':'different'})
        self.assertFalse(verify_published_insights(row,{**post,'text':'original','assets':[{'id':'asset1'}]},channel))

    def test_zero_filled_missing_metrics_never_become_measured_zero(self):
        row = dict(campaign_key='daily_rates', post_name='Daily Prices', date_sast='2026-12-06',
            published_at_sast=NOW.isoformat(), public_url='https://www.instagram.com/p/ABC/', buffer_post_id='buffer123')
        post = {'metricsUpdatedAt': NOW.isoformat(), 'metrics': [
            {'type':'views','name':'Views','value':25,'unit':'count'},
            {'type':'reach','name':'Reach','value':0,'unit':'count'},
            {'type':'comments','name':'Comments','value':0,'unit':'count'}]}
        result = snapshot(row, post, NOW)
        self.assertEqual(result['metrics']['views'], 25)
        self.assertIsNone(result['metrics']['reach'])
        self.assertIsNone(result['metrics']['comments'])
        self.assertEqual(result['raw_metrics'], post['metrics'])

    def test_no_provider_ingestion_timestamp_means_no_fresh_metrics(self):
        row=dict(campaign_key='daily_rates',post_name='Daily Prices',date_sast='2026-12-06',
                 published_at_sast=NOW.isoformat(),public_url='https://www.instagram.com/p/ABC/',buffer_post_id='buffer123')
        result=snapshot(row, {'metrics':None,'metricsUpdatedAt':None}, NOW)
        self.assertIsNone(result['collected_at_sast'])
        self.assertEqual(result['metric_status'],'awaiting_initial_sync')
        self.assertTrue(all(value is None for value in result['metrics'].values()))

    def test_receipt_pending_and_notification_posts_are_not_verified_publications(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'daily-rates/instagram-publications/2026-12-06.json'
            path.parent.mkdir(parents=True)
            row=dict(platform='instagram', provider='Buffer', status='ACCEPTED', campaign_key='daily_rates',
                date_sast='2026-12-06',buffer_post_id='buffer123',channel_id=CHANNEL_ID,organization_id=ORGANIZATION_ID)
            path.write_text(json.dumps(row))
            self.assertEqual(verified_receipts(Path(temp)), [])
            row.update(status='PUBLISHED',verification='NOTIFICATION_SENT')
            path.write_text(json.dumps(row))
            with self.assertRaises(AnalyticsError):
                verified_receipts(Path(temp))

    def test_wrong_channel_record_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'daily-rates/instagram-publications/2026-12-06.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(dict(platform='instagram',provider='Buffer',status='ACCEPTED',
                date_sast='2026-12-06',campaign_key='daily_rates',buffer_post_id='buffer123',
                channel_id='another',organization_id=ORGANIZATION_ID)))
            with self.assertRaises(AnalyticsError):
                load_records(Path(temp))

    def test_verified_receipt_is_visible_before_metrics_without_private_drafts(self):
        with tempfile.TemporaryDirectory() as temp:
            docs=Path(temp)/'docs'
            path=docs/'daily-rates/instagram-publications/2026-12-06.json'
            path.parent.mkdir(parents=True)
            row=dict(platform='instagram',provider='Buffer',status='PUBLISHED',campaign_key='daily_rates',
                date_sast='2026-12-06',buffer_post_id='buffer123',channel_id=CHANNEL_ID,organization_id=ORGANIZATION_ID,
                verification='BUFFER_AUTOMATIC_SENT_READBACK',published_at_sast=NOW.isoformat(),
                public_url='https://www.instagram.com/p/ABC/',mode='AFTER_VERIFIED_FACEBOOK')
            path.write_text(json.dumps(row))
            posts=load_posts(facebook_receipts=docs/'daily-rates/facebook-publications', snapshots=docs/'social-analytics/snapshots')
            self.assertEqual(len(posts),1)
            self.assertEqual(posts[0]['post_name'],'Daily Prices')
            self.assertIsNone(posts[0]['collected_at_sast'])
            page=render(posts=posts,now=NOW)
            self.assertIn('Tracked Instagram posts',page)
            self.assertIn('Awaiting first Buffer sync',page)
            self.assertIn('AWAITING FIRST SYNC',page)
            self.assertIn('after Facebook',page)


if __name__ == '__main__':
    unittest.main()
